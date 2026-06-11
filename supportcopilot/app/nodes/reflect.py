from __future__ import annotations

import logging

from langgraph.config import get_config, get_store

from app.llm import get_llm
from app.memory import save_episode, get_policy, set_policy
from app.state import CopilotState

log = logging.getLogger(__name__)

# How many AI turns between policy-refinement proposals.
_POLICY_REVIEW_INTERVAL = 10


def reflect_node(state: CopilotState) -> dict:
    try:
        _reflect(state)
    except Exception as exc:  # noqa: BLE001
        log.warning("reflect_node failed (non-fatal): %s", exc)
    return {}


def _reflect(state: CopilotState) -> None:
    store = get_store()
    customer_id = get_config()["configurable"].get("customer_id", "demo")

    # 1. Episode capture — only when a real answer was produced.
    answer = state.get("answer", "")
    question = state.get("question") or (
        state["messages"][-2].content
        if len(state["messages"]) >= 2
        else ""
    )
    if answer and question:
        summary = get_llm("fast").invoke(
            "In one sentence, summarise what happened in this support interaction.\n\n"
            f"Customer asked: {question}\n"
            f"Agent answered: {answer[:500]}"
        ).content.strip()
        save_episode(store, customer_id, summary)

    # 2. Policy-refinement proposal (infrequent, gated).
    ai_turn_count = sum(1 for m in state["messages"] if m.type == "ai")
    if ai_turn_count % _POLICY_REVIEW_INTERVAL != 0 or ai_turn_count == 0:
        return

    current_policy = get_policy(store)
    import uuid
    proposal = get_llm("fast").invoke(
        "You are a customer-support quality analyst. Based on the conversation below "
        "and the current policy, suggest ONE concise improvement to the policy. "
        "If no change is needed, reply 'NO_CHANGE'.\n\n"
        f"Current policy: {current_policy}\n\n"
        f"Recent interaction:\nCustomer: {question}\nAgent: {answer[:500]}"
    ).content.strip()

    if proposal and proposal != "NO_CHANGE":
        store.put(
            ("org", "policy_proposals"),
            str(uuid.uuid4()),
            {"proposal": proposal, "current": current_policy},
        )
        log.info("Policy-refinement proposal stored for admin review.")
