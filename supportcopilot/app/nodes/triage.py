
from __future__ import annotations

import json
import re
from typing import Literal, Optional

from pydantic import BaseModel, Field

from app.config import settings
from app.llm import get_llm
from app.logger import triage_log as log
from app.state import CopilotState

Category = Literal["billing", "technical", "account", "general"]


class Triage(BaseModel):
    category: Category
    confidence: Literal["high", "low"]


class Assessment(BaseModel):
    adequate: bool
    fallback_lane: Optional[Category] = None


def _parse_json(text: str, model):
    """Extract JSON from LLM response and parse into model, with fallback."""
    # Strip markdown code fences if present.
    text = re.sub(r"```(?:json)?\s*|\s*```", "", text).strip()
    # Find first {...} block.
    m = re.search(r"\{.*\}", text, re.DOTALL)
    if m:
        try:
            return model(**json.loads(m.group()))
        except Exception:
            pass
    return None


def triage_node(state: CopilotState) -> dict:
    last = state["messages"][-1].content
    log.info("── TRIAGE ── query=%r", last[:120])

    # Build a short prior-context snippet so triage can classify follow-up replies
    # like "business" or "yes" correctly relative to what was asked before.
    prior_msgs = [m for m in state["messages"][:-1] if m.type in ("human", "ai")][-4:]
    context_lines = []
    for m in prior_msgs:
        role = "Customer" if m.type == "human" else "Agent"
        context_lines.append(f"{role}: {m.content[:200]}")
    context_block = "\n".join(context_lines)
    context_section = f"\nConversation so far:\n{context_block}\n" if context_block else ""

    prompt = (
        "Classify the LATEST customer message into a support category. "
        "Use the conversation context to resolve short follow-up replies (e.g. a plan name "
        "after the agent listed plans → account; an invoice number after asking about refunds → billing).\n"
        "Reply with ONLY valid JSON, no other text.\n\n"
        "JSON format: {\"category\": \"<billing|technical|account|general>\", \"confidence\": \"<high|low>\"}\n\n"
        "Decide using these rules, in order:\n"
        "1. If the customer asks about THEIR OWN account data — their plan, their charges, "
        "their invoices, their seats, their status, their payment method — route to 'account' "
        "(plan/seats/status/payment-method questions) or 'billing' (invoice/charge history, "
        "disputing a charge, or requesting a refund). Payment method (which card/method is on "
        "file) is ALWAYS 'account', never 'billing' — it comes from get_account_plan, not "
        "invoices. This applies to READS ('what is my plan?', 'show my invoices') AND actions "
        "('change my plan', 'refund this'). These answers come from the customer's record, NOT the knowledge base.\n"
        "1b. ADMIN ROSTER/REPORTING queries that ask for a LIST of customers, or about ANOTHER "
        "named customer's account — e.g. 'list customers on the Free plan', 'who is on Business?', "
        "'what plan is Daniel Davis on?', 'show invoices for cust-0008' — also route to 'account' "
        "(plan/customer-list questions) or 'billing' (invoice questions). These come from the "
        "database via admin tools, NOT the knowledge base, and are NEVER 'general'.\n"
        "2. A GENERIC question about HOW something works, the POLICY, or a TIMEFRAME — "
        "'how do I…', 'steps to…', 'where do I…', 'how long does X take', 'how many days…', "
        "'what is the refund/cancellation policy', 'when will I get my money back' — with no "
        "reference to one of the customer's OWN specific charges/invoices is 'technical', even "
        "when it mentions refunds, billing, or account settings. These answers come from the "
        "knowledge base, NOT the customer's record. "
        "Key test: a refund REQUEST/ACTION on the customer's own charge → billing; a question "
        "ABOUT the refund process, timing, or policy → technical.\n\n"
        "billing   = the customer's own charges/invoices — view invoices, issue a refund, dispute a charge\n"
        "technical = generic how-to questions, procedural steps, errors, troubleshooting (answer from knowledge base)\n"
        "account   = subscription/plan data — view/change plan, seats, cancel, reactivate, payment method on file, "
        "plan selection replies, AND admin roster queries listing customers by plan (e.g. 'customers on the Business plan')\n"
        "general   = greetings, out-of-scope, anything else\n"
        f"{context_section}"
        f"\nLatest message: {last}"
    )
    raw = get_llm("fast").invoke(prompt).content
    result = _parse_json(raw, Triage)
    if result is None:
        log.warning("Triage JSON parse failed on %r — falling back to general", raw[:80])
        result = Triage(category="general", confidence="low")

    log.info("── TRIAGE ── routed to=%s confidence=%s", result.category, result.confidence)
    return {
        "category": result.category,
        "question": last,
        "route_count": 0,
    }


def assess_node(state: CopilotState) -> dict:
    """Run after a worker. Check adequacy and optionally pick a fallback lane."""
    route_count = state.get("route_count", 0)
    answer = state.get("answer", "")
    category = state.get("category", "?")

    if not answer and not any(m.type == "ai" and m.content for m in state.get("messages", [])):
        log.warning("── ASSESS ── worker=%s produced no answer → re-routing to general", category)
        return {"category": "general", "route_count": route_count + 1}

    failure_markers = [
        "couldn't find", "don't have", "no relevant", "unable to",
        "i apologize", "sorry, i", "not sure",
    ]
    if not any(m in answer.lower() for m in failure_markers):
        log.info("── ASSESS ── worker=%s adequate=True route_count=%d", category, route_count + 1)
        return {"route_count": route_count + 1}

    log.info("── ASSESS ── worker=%s failure markers detected — asking LLM", category)
    prompt = (
        "A customer asked: {q}\n\nThe agent replied: {a}\n\n"
        "Was this a useful, complete answer? Reply with ONLY valid JSON:\n"
        "{{\"adequate\": <true|false>, \"fallback_lane\": \"<billing|technical|account|general|null>\"}}"
    ).format(q=state.get("question", ""), a=answer[:600])

    try:
        raw = get_llm("fast").invoke(prompt).content
        verdict = _parse_json(raw, Assessment)
        if verdict and not verdict.adequate and verdict.fallback_lane:
            log.warning("── ASSESS ── adequate=False → re-routing to %s", verdict.fallback_lane)
            return {"category": verdict.fallback_lane, "route_count": route_count + 1}
        log.info("── ASSESS ── adequate=True (LLM verdict) route_count=%d", route_count + 1)
    except Exception:  # noqa: BLE001
        pass

    return {"route_count": route_count + 1}


def route_from_triage(
    state: CopilotState,
) -> Literal["billing_agent", "rag", "account_agent", "general"]:
    return {
        "billing": "billing_agent",
        "technical": "rag",
        "account": "account_agent",
        "general": "general",
    }[state["category"]]


def route_from_assess(
    state: CopilotState,
) -> Literal["billing_agent", "rag", "account_agent", "general", "__end__"]:
    if state.get("route_count", 0) >= settings.max_routes:
        return "__end__"
    if not state.get("answer"):
        return route_from_triage(state)
    return "__end__"
