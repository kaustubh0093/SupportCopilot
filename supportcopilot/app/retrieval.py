
from __future__ import annotations

import logging
from functools import lru_cache
from pathlib import Path
from typing import List

from langchain_core.documents import Document

from app.config import settings
from app.embeddings import get_embeddings

log = logging.getLogger(__name__)


@lru_cache(maxsize=1)
def get_vectorstore():
    from langchain_community.vectorstores import FAISS

    index_dir = Path(settings.faiss_index_path)
    if not (index_dir / "index.faiss").exists():
        raise FileNotFoundError(
            f"No FAISS index at {index_dir}. Run:  python -m scripts.ingest_kb"
        )
    return FAISS.load_local(
        str(index_dir), get_embeddings(), allow_dangerous_deserialization=True
    )


@lru_cache(maxsize=1)
def _get_retriever(k: int):
    """Hybrid BM25+dense retriever (returns up to k docs per query)."""
    vs = get_vectorstore()
    vector_retriever = vs.as_retriever(search_kwargs={"k": k})
    docs = list(vs.docstore._dict.values())
    if not docs:
        log.warning("KB appears empty — returning vector-only retriever.")
        return vector_retriever
    try:
        from langchain_classic.retrievers import EnsembleRetriever
        from langchain_community.retrievers import BM25Retriever

        bm25 = BM25Retriever.from_documents(docs)
        bm25.k = k
        return EnsembleRetriever(
            retrievers=[bm25, vector_retriever], weights=[0.4, 0.6]
        )
    except Exception as exc:  # noqa: BLE001
        log.warning("Hybrid retriever unavailable (%s); using vector-only.", exc)
        return vector_retriever


def retrieve(question: str) -> List[Document]:
    """Hybrid BM25+dense retrieval, top retrieval_k docs."""
    docs = _get_retriever(settings.retrieval_k).invoke(question)
    return docs[: settings.retrieval_k]


def doc_title(d: Document) -> str:
    return d.metadata.get("title", d.metadata.get("source", "doc"))


def citations(docs: List[Document]) -> List[str]:
    seen, out = set(), []
    for d in docs:
        title = d.metadata.get("title", d.metadata.get("source"))
        if title and title not in seen:
            seen.add(title)
            out.append(title)
    return out
