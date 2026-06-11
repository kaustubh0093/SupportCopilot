"""Centralised logging for SupportCopilot.

All nodes import `log` from here so every log line shares the same format:

    2026-06-10 10:23:45 | INFO  | TRIAGE      | category=billing confidence=high query="I want a refund"
    2026-06-10 10:23:46 | INFO  | AGENT       | billing_agent step=1 tool=lookup_invoices args={"limit": 3}
    2026-06-10 10:23:46 | INFO  | AGENT       | billing_agent step=1 tool=lookup_invoices result_len=142
    2026-06-10 10:23:47 | INFO  | HITL        | action=issue_refund customer=demo args={"amount": 29.0} → WAITING
    2026-06-10 10:23:49 | INFO  | HITL        | action=issue_refund decision=approve
    2026-06-10 10:23:49 | INFO  | ASSESS      | adequate=True route_count=1
    2026-06-10 10:23:49 | INFO  | GUARDRAILS  | status=blocked pattern=jailbreak

Set LOG_LEVEL=DEBUG in .env for full message content (default INFO).
"""
from __future__ import annotations

import logging
import os

LOG_LEVEL = os.environ.get("LOG_LEVEL", "INFO").upper()

# One handler on the root logger — all app.* loggers propagate to it.
logging.basicConfig(
    level=LOG_LEVEL,
    format="%(asctime)s | %(levelname)-5s | %(name)-12s | %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)

# Per-subsystem loggers — import these in each module.
triage_log   = logging.getLogger("TRIAGE")
agent_log    = logging.getLogger("AGENT")
hitl_log     = logging.getLogger("HITL")
rag_log      = logging.getLogger("RAG")
assess_log   = logging.getLogger("ASSESS")
guard_log    = logging.getLogger("GUARDRAILS")
memory_log   = logging.getLogger("MEMORY")
reflect_log  = logging.getLogger("REFLECT")
api_log      = logging.getLogger("API")
db_log       = logging.getLogger("DB")
