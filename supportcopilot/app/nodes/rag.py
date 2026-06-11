r"""Agentic RAG, expressed as a subgraph (NB 05-07, 09).

Flow:
  retrieve -> grade_documents -> (generate | rewrite -> retrieve ...)
                                          \-> web_search (fallback) -> generate
  generate -> grade_answer -> (END | rewrite ...)

The subgraph shares CopilotState with the parent graph, so it reads
state["question"] and writes state["answer"]/["citations"].
"""
from __future__ import annotations

from typing import Literal

from app.config import settings
from app.llm import get_llm
from app.logger import rag_log as log
from app.retrieval import retrieve as kb_retrieve, doc_title, citations as get_citations
from app.state import CopilotState


# --- graders (JSON prompt — no with_structured_output to avoid provider quirks) ---
import re as _re


def _grade_docs(question: str, docs: list[str]) -> list[str]:
    """One LLM call grading all docs; returns the relevant ones."""
    numbered = "\n\n".join(f"[{i}] {d[:800]}" for i, d in enumerate(docs))
    prompt = (
        f"Which of these documents help answer the question?\n"
        f"Question: {question}\n\nDocuments:\n{numbered}\n\n"
        'Reply ONLY with JSON like {"relevant": [0, 2]} listing the relevant document numbers '
        '(empty list if none).'
    )
    raw = get_llm("strong").invoke(prompt).content
    m = _re.search(r'"relevant"\s*:\s*\[([\d,\s]*)\]', raw)
    if not m:
        return docs  # unparseable grade -> keep everything
    keep = {int(n) for n in m.group(1).replace(" ", "").split(",") if n}
    return [d for i, d in enumerate(docs) if i in keep]


def _grade_answer(question: str, context: str, answer: str) -> bool:
    prompt = (
        f"Is this answer grounded in the provided context?\n"
        f"Question: {question}\nContext: {context[:1000]}\nAnswer: {answer[:500]}\n\n"
        'Reply ONLY with {"grounded": "yes"} or {"grounded": "no"}'
    )
    raw = get_llm("strong").invoke(prompt).content
    m = _re.search(r'"grounded"\s*:\s*"(\w+)"', raw)
    return (m.group(1) if m else "yes") == "yes"


# --- nodes ----------------------------------------------------------------
def retrieve_node(state: CopilotState) -> dict:
    q = state.get("question") or state["messages"][-1].content
    log.info("── RAG RETRIEVE ── query=%r try=%d", q[:100], state.get("rag_tries", 0))
    docs = kb_retrieve(q)
    log.info("── RAG RETRIEVE ── got %d docs citations=%s", len(docs), get_citations(docs))
    return {
        "question": q,
        # Keep the source title with each chunk so generation sees labelled context.
        "documents": [f"[{doc_title(d)}]\n{d.page_content}" for d in docs],
        "citations": get_citations(docs),
    }


def grade_documents_node(state: CopilotState) -> dict:
    docs = state.get("documents", [])
    try:
        kept = _grade_docs(state["question"], docs) if docs else []
    except Exception:  # noqa: BLE001 - if grading fails, keep everything
        kept = docs
    log.info("── RAG GRADE ── kept %d/%d docs", len(kept), len(docs))
    return {"documents": kept}


def rewrite_node(state: CopilotState) -> dict:
    original = state["messages"][-1].content
    llm = get_llm("fast")
    new_q = llm.invoke(
        "Rewrite this customer question to be clearer for document retrieval. "
        "Return only the query.\n\n" + original
    ).content.strip()
    log.info("── RAG REWRITE ── try=%d original=%r → %r",
             state.get("rag_tries", 0) + 1, original[:60], new_q[:60])
    return {"question": new_q, "rag_tries": state.get("rag_tries", 0) + 1}


def web_search_node(state: CopilotState) -> dict:
    """Fallback when the KB has nothing relevant (NB 07)."""
    if not settings.web_search_enabled:
        log.info("── RAG WEB SEARCH ── disabled (no TAVILY_API_KEY)")
        return {"used_web": False}
    try:
        from langchain_tavily import TavilySearch

        search = TavilySearch(max_results=3, tavily_api_key=settings.tavily_api_key)
        results = search.invoke({"query": state["question"]}).get("results", [])
        texts = [r["content"] for r in results if isinstance(r, dict) and "content" in r]
        return {"documents": texts, "citations": ["web search"], "used_web": True}
    except Exception as exc:  # noqa: BLE001
        log.warning("Web search failed: %s", exc)
        return {"used_web": False}


def generate_node(state: CopilotState) -> dict:
    docs = state.get("documents", [])
    context = "\n\n".join(docs) or "(no relevant documents found)"
    original = state["messages"][-1].content
    cites = state.get("citations", [])
    cite_line = f"\n\nSources: {', '.join(cites)}" if cites else ""
    log.info("── RAG GENERATE ── question=%r doc_count=%d", original[:80], len(docs))
    llm = get_llm("strong")
    answer = llm.invoke(
        "You are a customer-support assistant. Answer using ONLY the context below.\n"
        "RULES:\n"
        "- Only state facts that are explicitly written in the context.\n"
        "- Do NOT add, infer, or invent any details not present in the context.\n"
        "- If the context does not contain enough information to answer, say exactly: "
        "'I don't have that information in our knowledge base. Let me escalate this to our support team.'\n"
        "- Do not mention platforms, URLs, products, or features that are not listed in the context.\n\n"
        f"Context:\n{context}\n\n"
        f"Question: {original}"
    ).content
    return {"answer": answer + cite_line}


# --- routers --------------------------------------------------------------
def decide_after_grading(state: CopilotState) -> Literal["generate", "rewrite", "web_search"]:
    if state.get("documents"):
        return "generate"
    if state.get("rag_tries", 0) < settings.max_rag_retries:
        return "rewrite"
    # out of retries with no docs -> try the web (or generate a graceful miss)
    return "web_search" if settings.web_search_enabled else "generate"


def decide_after_generation(state: CopilotState) -> Literal["useful", "rewrite"]:
    if state.get("used_web") or state.get("rag_tries", 0) >= settings.max_rag_retries:
        return "useful"
    context = "\n".join(state.get("documents", [])) or "(none)"
    try:
        grounded = _grade_answer(state.get("question", ""), context, state.get("answer", ""))
        return "useful" if grounded else "rewrite"
    except Exception:  # noqa: BLE001
        return "useful"


# --- subgraph builder -----------------------------------------------------
def build_rag_subgraph():
    from langgraph.graph import StateGraph, START, END

    b = StateGraph(CopilotState)
    b.add_node("retrieve", retrieve_node)
    b.add_node("grade_documents", grade_documents_node)
    b.add_node("rewrite", rewrite_node)
    b.add_node("web_search", web_search_node)
    b.add_node("generate", generate_node)

    b.add_edge(START, "retrieve")
    b.add_edge("retrieve", "grade_documents")
    b.add_conditional_edges(
        "grade_documents",
        decide_after_grading,
        {"generate": "generate", "rewrite": "rewrite", "web_search": "web_search"},
    )
    b.add_edge("rewrite", "retrieve")
    b.add_edge("web_search", "generate")
    b.add_conditional_edges(
        "generate", decide_after_generation, {"useful": END, "rewrite": "rewrite"}
    )
    return b.compile()
