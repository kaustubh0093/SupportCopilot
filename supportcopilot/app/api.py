from __future__ import annotations

import logging
import os
import time
from typing import Any, Optional

from fastapi import FastAPI, HTTPException
from langchain_core.messages import AIMessage, HumanMessage
from langgraph.types import Command
from pydantic import BaseModel

from app.config import settings
from app.graph import get_app
from app.token_tracker import UsageTracker

# ---------------------------------------------------------------------------
# Logging — JSON-structured in production, human-readable in dev.
# ---------------------------------------------------------------------------
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)-8s %(name)s  %(message)s",
)
log = logging.getLogger("supportcopilot.api")

# Activate LangSmith tracing if configured.
if settings.langsmith_enabled:
    os.environ.setdefault("LANGCHAIN_TRACING_V2", "true")
    os.environ.setdefault("LANGCHAIN_PROJECT", os.environ.get("LANGSMITH_PROJECT", "supportcopilot"))
    log.info("LangSmith tracing enabled (project=%s).", os.environ.get("LANGCHAIN_PROJECT"))


# ---------------------------------------------------------------------------
# App + startup
# ---------------------------------------------------------------------------
api = FastAPI(title="SupportCopilot API", version="2.0")
app = api  # ASGI entry point: `uvicorn app.api:app`

_graph = None  # loaded lazily on first request so startup stays fast


def _get_graph():
    global _graph
    if _graph is None:
        _graph = get_app()
    return _graph


# ---------------------------------------------------------------------------
# Request / response models
# ---------------------------------------------------------------------------
class ChatRequest(BaseModel):
    thread_id: str
    customer_id: str = "demo"
    message: str
    role: str = "customer"                       # "customer" | "admin"
    target_customer_id: Optional[str] = None     # admin: which customer to inspect


class ResumeRequest(BaseModel):
    thread_id: str
    customer_id: str = "demo"
    decision: str            # "approve" | "reject"
    amount: Optional[float] = None
    args: Optional[dict] = None   # override tool args (e.g. edited refund amount)
    role: str = "customer"
    target_customer_id: Optional[str] = None


class ApprovalRequest(BaseModel):
    decision: str            # "approve" | "reject"


class PolicyRequest(BaseModel):
    text: str


class PolicyApproveRequest(BaseModel):
    proposal_key: str


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def _config(thread_id: str, customer_id: str, role: str = "customer",
            target_customer_id: Optional[str] = None) -> dict:
    return {
        "configurable": {
            "thread_id": thread_id,
            "customer_id": customer_id,
            "role": role,
            "target_customer_id": target_customer_id,
        },
        "recursion_limit": settings.recursion_limit,
    }


def _last_ai_content(result: dict) -> str:
    msgs = result.get("messages", [])
    ai = next((m for m in reversed(msgs) if isinstance(m, AIMessage) and m.content), None)
    return ai.content if ai else result.get("answer", "")


def _tool_trace(result: dict) -> list[dict]:
    """Extract tool-call/observation pairs for the UI's reasoning display."""
    from langchain_core.messages import ToolMessage
    pairs = []
    msgs = result.get("messages", [])
    for i, m in enumerate(msgs):
        if isinstance(m, AIMessage) and m.tool_calls:
            for tc in m.tool_calls:
                obs = next(
                    (tm.content for tm in msgs[i + 1:] if isinstance(tm, ToolMessage) and tm.tool_call_id == tc["id"]),
                    None,
                )
                pairs.append({"tool": tc["name"], "args": tc.get("args", {}), "result": obs})
    return pairs


def _shape(result: dict, elapsed_ms: int, usage: Optional[UsageTracker] = None) -> dict:
    if "__interrupt__" in result:
        return {
            "status": "approval_required",
            "interrupt": result["__interrupt__"][0].value,
        }
    return {
        "status": "answer",
        "answer": _last_ai_content(result),
        "metadata": {
            "category": result.get("category", ""),
            "citations": result.get("citations", []),
            "tool_trace": _tool_trace(result),
            "elapsed_ms": elapsed_ms,
            "usage": usage.summary() if usage else None,
        },
    }


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------
@api.get("/health")
def health() -> dict:
    graph_ok = True
    try:
        _get_graph()
    except Exception as exc:  # noqa: BLE001
        graph_ok = False
        log.error("Graph failed to load: %s", exc)
    return {
        "status": "ok" if graph_ok else "degraded",
        "graph": "ok" if graph_ok else "error",
        "persistence": settings.persistence_backend,
        "langsmith": settings.langsmith_enabled,
    }


@api.post("/chat")
def chat(req: ChatRequest) -> dict:
    t0 = time.monotonic()
    log.info("CHAT thread=%s customer=%s", req.thread_id, req.customer_id)
    usage = UsageTracker()
    config = _config(req.thread_id, req.customer_id, req.role, req.target_customer_id)
    config["callbacks"] = [usage]
    result = _get_graph().invoke(
        {"messages": [HumanMessage(req.message)]},
        config,
    )
    elapsed = int((time.monotonic() - t0) * 1000)
    usage.log_summary(req.thread_id)
    log.info("CHAT done thread=%s elapsed=%dms status=%s",
             req.thread_id, elapsed, "interrupt" if "__interrupt__" in result else "answer")
    return _shape(result, elapsed, usage)


@api.post("/resume")
def resume(req: ResumeRequest) -> dict:
    t0 = time.monotonic()
    log.info("RESUME thread=%s decision=%s", req.thread_id, req.decision)
    decision: dict[str, Any] = {"decision": req.decision}
    if req.amount is not None:
        decision["amount"] = req.amount
    if req.args:
        decision["args"] = req.args
    usage = UsageTracker()
    config = _config(req.thread_id, req.customer_id, req.role, req.target_customer_id)
    config["callbacks"] = [usage]
    result = _get_graph().invoke(
        Command(resume=decision),
        config,
    )
    elapsed = int((time.monotonic() - t0) * 1000)
    usage.log_summary(req.thread_id)
    return _shape(result, elapsed, usage)


# ---------------------------------------------------------------------------
# Admin: approval queue (customers' risky actions await admin decision)
# ---------------------------------------------------------------------------
@api.get("/notifications")
def notifications(customer_id: str, consume: bool = False) -> dict:
    """Resolved-approval notices for a customer (UI polls this for a banner).

    By default this is a non-destructive peek so the banner can show repeatedly
    until the customer's next chat turn consumes it. Pass consume=true to mark
    them seen (e.g. after the banner has been displayed and dismissed).
    """
    from app import data_layer
    fn = data_layer.consume_resolved_approvals if consume else data_layer.peek_resolved_approvals
    items = fn(customer_id)
    return {"notifications": items}


@api.get("/admin/approvals")
def list_approvals() -> dict:
    from app import data_layer
    items = data_layer.list_pending_approvals()
    # JSON-serialize datetimes/Decimals defensively.
    for it in items:
        it["created_at"] = str(it.get("created_at", ""))
    return {"approvals": items}


@api.post("/admin/approvals/{approval_id}")
def resolve_approval(approval_id: int, req: ApprovalRequest) -> dict:
    from app import data_layer
    if req.decision not in ("approve", "reject"):
        raise HTTPException(status_code=400, detail="decision must be approve|reject")
    result = data_layer.resolve_approval(approval_id, req.decision)
    if result.get("status") == "error":
        raise HTTPException(status_code=404, detail=result["message"])
    log.info("APPROVAL %s -> %s", approval_id, req.decision)
    return result


@api.get("/admin/customers")
def search_customers(name: str = "") -> dict:
    """Lookup customers by partial name (admin UI helper)."""
    from app import data_layer
    if not name:
        return {"customers": []}
    matches = data_layer.find_customers_by_name(name, limit=20)
    for m in matches:
        m["monthly_charge"] = float(m["monthly_charge"])
    return {"customers": matches}


# ---------------------------------------------------------------------------
# Admin: policy management
# ---------------------------------------------------------------------------
@api.get("/admin/policy-proposals")
def list_proposals() -> dict:
    from app.persistence import get_persistence
    _, store = get_persistence()
    hits = store.search(("org", "policy_proposals"), query="policy improvement", limit=20)
    return {"proposals": [{"key": h.key, **h.value} for h in hits]}


@api.post("/admin/policy-approve")
def approve_proposal(req: PolicyApproveRequest) -> dict:
    from app.persistence import get_persistence
    from app.memory import set_policy
    _, store = get_persistence()
    item = store.get(("org", "policy_proposals"), req.proposal_key)
    if not item:
        raise HTTPException(status_code=404, detail="Proposal not found.")
    set_policy(store, item.value["proposal"])
    store.delete(("org", "policy_proposals"), req.proposal_key)
    log.info("Policy updated via approved proposal %s.", req.proposal_key)
    return {"status": "applied", "new_policy": item.value["proposal"]}


@api.post("/admin/policy")
def set_policy_direct(req: PolicyRequest) -> dict:
    from app.persistence import get_persistence
    from app.memory import set_policy
    _, store = get_persistence()
    set_policy(store, req.text)
    log.info("Policy overridden directly.")
    return {"status": "ok"}


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("app.api:app", host="0.0.0.0", port=8000, reload=False)
