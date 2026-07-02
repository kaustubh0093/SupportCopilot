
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
