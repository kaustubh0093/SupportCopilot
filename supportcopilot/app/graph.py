from __future__ import annotations

from functools import lru_cache

from langgraph.graph import StateGraph, START, END

from app.nodes.account_agent import account_agent_node
from app.nodes.billing_agent import billing_agent_node
from app.nodes.common import finalize_node, general_node, recall_memory_node
from app.nodes.guardrails import guardrails_input_node, route_after_guardrails
from app.nodes.rag import build_rag_subgraph
from app.nodes.reflect import reflect_node
from app.nodes.summarize import should_summarize, summarize_node
from app.nodes.triage import (
    assess_node,
    route_from_assess,
    route_from_triage,
    triage_node,
)
from app.persistence import get_persistence
from app.state import CopilotState

_WORKERS = ("billing_agent", "account_agent", "rag", "general")


def build_graph():
    graph = StateGraph(CopilotState)

    graph.add_node("guardrails_in", guardrails_input_node)
    graph.add_node("recall_memory", recall_memory_node)
    graph.add_node("triage", triage_node)
    graph.add_node("billing_agent", billing_agent_node)
    graph.add_node("account_agent", account_agent_node)
    graph.add_node("rag", build_rag_subgraph())
    graph.add_node("general", general_node)
    graph.add_node("assess", assess_node)
    graph.add_node("finalize", finalize_node)
    graph.add_node("summarize", summarize_node)
    graph.add_node("reflect", reflect_node)

    graph.add_edge(START, "guardrails_in")
    # If blocked → skip everything, go straight to reflect (which just records the episode).
    graph.add_conditional_edges(
        "guardrails_in",
        route_after_guardrails,
        {"pass": "recall_memory", "blocked": "reflect"},
    )
    graph.add_edge("recall_memory", "triage")

    graph.add_conditional_edges("triage", route_from_triage, {w: w for w in _WORKERS})

    for worker in _WORKERS:
        graph.add_edge(worker, "assess")

    graph.add_conditional_edges(
        "assess",
        route_from_assess,
        {**{w: w for w in _WORKERS}, "__end__": "finalize"},
    )

    graph.add_conditional_edges(
        "finalize",
        should_summarize,
        {"summarize": "summarize", "__end__": "reflect"},
    )
    graph.add_edge("summarize", "reflect")
    graph.add_edge("reflect", END)

    return graph


@lru_cache(maxsize=1)
def get_app():
    checkpointer, store = get_persistence()
    return build_graph().compile(checkpointer=checkpointer, store=store)


def build_uncompiled_for_viz():
    return build_graph().compile()
