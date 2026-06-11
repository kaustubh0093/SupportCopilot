"""Shared nodes: memory-aware preamble, general chat, and answer finalization.

These wire the long-term memory (NB 13-15) into the conversation and convert a
worker's `answer` into a chat message.
"""
from __future__ import annotations

from langchain_core.messages import AIMessage, SystemMessage, ToolMessage
from langgraph.config import get_config, get_store

from app.llm import get_llm
from app.memory import build_memory_block, get_policy, save_fact
from app.state import CopilotState


def _customer_id() -> str:
    return get_config()["configurable"].get("customer_id", "demo")


def recall_memory_node(state: CopilotState) -> dict:
    """Runs first each turn: nothing to write to state, but it warms semantic recall.

    We don't mutate state here — recall happens at prompt-build time in workers
    via build_memory_block — but this node is a clean hook if you want to stash
    recalled memory into state for inspection/streaming.
    """
    return {}


def general_node(state: CopilotState) -> dict:
    """Plain chat with long-term memory + procedural policy injected (NB 13-15)."""
    store = get_store()
    customer_id = _customer_id()
    last = state["messages"][-1].content

    memory_block = build_memory_block(store, customer_id, last)
    policy = get_policy(store)
    summary = state.get("summary", "")

    sys = SystemMessage(
        "You are SupportCopilot, a friendly customer-support assistant.\n"
        f"Behaviour policy: {policy}\n\n"
        f"{memory_block}\n\n"
        + (f"Summary of earlier conversation: {summary}\n" if summary else "")
    )
    # Strip tool-call messages — Groq rejects AIMessages with tool_calls on a
    # non-tool-bound LLM ("Tools should have a name!").
    safe_msgs = [
        m for m in state["messages"]
        if not isinstance(m, ToolMessage) and not getattr(m, "tool_calls", None)
    ]
    resp = get_llm("strong").invoke([sys] + safe_msgs)
    return {"answer": resp.content, "messages": [resp]}


def finalize_node(state: CopilotState) -> dict:
    """For worker paths (RAG) whose answer isn't yet a chat message.

    Also opportunistically saves a durable fact if the customer shared one.
    """
    store = get_store()
    customer_id = _customer_id()
    last_human = state["messages"][-1].content if state["messages"] else ""

    # naive fact capture (NB 15): "my ...", "I am ...", "I prefer ..."
    low = last_human.lower()
    if any(k in low for k in ("my ", "i am ", "i'm ", "i prefer", "i want", "i need")):
        try:
            save_fact(store, customer_id, last_human)
        except Exception:  # noqa: BLE001
            pass

    answer = state.get("answer", "")
    # If the answer wasn't already appended as a message (RAG path), append it.
    needs_message = not (
        state["messages"]
        and isinstance(state["messages"][-1], AIMessage)
        and state["messages"][-1].content == answer
    )
    if answer and needs_message:
        return {"messages": [AIMessage(answer)]}
    return {}
