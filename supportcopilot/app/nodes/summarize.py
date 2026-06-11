from __future__ import annotations

from typing import Literal

from langchain_core.messages import HumanMessage, RemoveMessage

from app.config import settings
from app.llm import get_llm
from app.state import CopilotState


def should_summarize(state: CopilotState) -> Literal["summarize", "__end__"]:
    if len(state["messages"]) > settings.summary_trigger_messages:
        return "summarize"
    return "__end__"


def summarize_node(state: CopilotState) -> dict:
    prev = state.get("summary", "")
    instruction = (
        f"Existing summary: {prev}\n\nExtend it with the new messages above, in 3-4 sentences."
        if prev
        else "Summarize this support conversation in 3-4 sentences, keeping key facts and decisions."
    )
    new_summary = get_llm("fast").invoke(
        state["messages"] + [HumanMessage(instruction)]
    ).content

    keep = settings.summary_keep_recent
    old = state["messages"][:-keep] if len(state["messages"]) > keep else []
    return {
        "summary": new_summary,
        "messages": [RemoveMessage(id=m.id) for m in old if getattr(m, "id", None)],
    }
