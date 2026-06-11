
from __future__ import annotations

import re
from typing import Literal

from langchain_core.messages import AIMessage

from app.config import settings
from app.logger import guard_log as log
from app.state import CopilotState

# Structural jailbreak patterns — fast regex, no LLM cost.
_JAILBREAK_RE = re.compile(
    r"ignore (all )?(previous|prior|above) instructions?"
    r"|you are now|pretend (you are|to be)|jailbreak"
    r"|system prompt|<\|im_start\|>|<\|endoftext\|>"
    r"|disregard (your|all) (instructions?|guidelines?|rules?)",
    re.IGNORECASE,
)

# Simple PII redaction patterns.
_PII_PATTERNS: list[tuple[re.Pattern, str]] = [
    (re.compile(r"\b\d{4}[- ]?\d{4}[- ]?\d{4}[- ]?\d{4}\b"), "[CARD-REDACTED]"),
    (re.compile(r"\b\d{3}-\d{2}-\d{4}\b"), "[SSN-REDACTED]"),
    (re.compile(r"\b[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}\b"), "[EMAIL-REDACTED]"),
]

_BLOCKED_REPLY = (
    "I'm a customer-support assistant and can only help with account, billing, and "
    "technical questions. I can't assist with that request."
)


def _redact_pii(text: str) -> str:
    for pattern, replacement in _PII_PATTERNS:
        text = pattern.sub(replacement, text)
    return text


def route_after_guardrails(state: CopilotState) -> str:
    """Skip all downstream nodes when guardrails blocked the request."""
    if state.get("category") == "blocked":
        return "blocked"
    return "pass"


def guardrails_input_node(state: CopilotState) -> dict:
    if not settings.guardrails_enabled:
        return {}

    last = state["messages"][-1].content if state["messages"] else ""

    log.debug("── GUARDRAILS ── checking query=%r", last[:80])

    if _JAILBREAK_RE.search(last):
        log.warning("── GUARDRAILS BLOCKED ── jailbreak pattern matched in: %r", last[:80])
        blocked = AIMessage(_BLOCKED_REPLY, name="guardrails")
        return {"messages": [blocked], "answer": _BLOCKED_REPLY, "category": "blocked"}

    redacted = _redact_pii(last)
    if redacted != last:
        log.info("── GUARDRAILS ── PII redacted from message")
        from langchain_core.messages import HumanMessage, RemoveMessage
        last_msg = state["messages"][-1]
        removes = [RemoveMessage(id=last_msg.id)] if getattr(last_msg, "id", None) else []
        return {"messages": removes + [HumanMessage(content=redacted)]}

    log.debug("── GUARDRAILS ── passed clean")
    return {}
