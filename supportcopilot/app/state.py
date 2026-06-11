"""The graph State.

Extends MessagesState (which gives us `messages` with the add_messages reducer)
with the fields the copilot needs across nodes.
"""
from __future__ import annotations

from typing import Dict, List, Optional

from langgraph.graph import MessagesState


class CopilotState(MessagesState):
    # Triage result: billing | technical | account | general
    category: str

    # Supervisor bookkeeping: how many times we've routed this turn (loop cap).
    route_count: int

    # Running summary of older turns (history management, NB 12)
    summary: str

    # RAG working fields (NB 05-07)
    question: str                 # current (possibly rewritten) retrieval query
    documents: List[str]          # retrieved chunk texts
    citations: List[str]          # source titles for the answer
    rag_tries: int                # retry counter for the agentic-RAG loop
    used_web: bool                # whether the web fallback fired

    # The final assistant answer produced by a worker (before it becomes a message)
    answer: str


