
from __future__ import annotations

import threading

import psycopg
from psycopg.rows import dict_row

from app.config import settings

# A small connection pool keeps this fast under uvicorn's thread pool while
# avoiding per-request connection overhead. psycopg_pool ships with psycopg[pool];
# if it's unavailable we fall back to a lock-guarded single connection.
_pool = None
_fallback_conn: psycopg.Connection | None = None
_lock = threading.Lock()


def _ensure() -> None:
    global _pool, _fallback_conn
    if _pool is not None or _fallback_conn is not None:
        return
    if not settings.pg_dsn:
        raise RuntimeError("DATABASE_URL is not set. Add it to your .env.")
    try:
        from psycopg_pool import ConnectionPool
        _pool = ConnectionPool(
            settings.pg_dsn, min_size=1, max_size=10, open=True,
            kwargs={"row_factory": dict_row, "autocommit": True},
        )
    except ImportError:
        _fallback_conn = psycopg.connect(
            settings.pg_dsn, autocommit=True, row_factory=dict_row
        )


def _q(sql: str, params: tuple = ()) -> list[dict]:
    _ensure()
    if _pool is not None:
        with _pool.connection() as conn:
            return conn.execute(sql, params).fetchall()
    with _lock:
        return _fallback_conn.execute(sql, params).fetchall()


def _run(sql: str, params: tuple = ()) -> None:
    _ensure()
    if _pool is not None:
        with _pool.connection() as conn:
            conn.execute(sql, params)
        return
    with _lock:
        _fallback_conn.execute(sql, params)


def _log_event(customer_id: str, event_type: str, detail: str,
               old_value: str = None, new_value: str = None) -> None:
    _run(
        "INSERT INTO account_events (customer_id, event_type, detail, old_value, new_value) "
        "VALUES (%s, %s, %s, %s, %s)",
        (customer_id, event_type, detail, old_value, new_value),
    )


def ensure_approvals_table() -> None:
    """Create the pending_approvals queue table if it doesn't exist."""
    _run(
        "CREATE TABLE IF NOT EXISTS pending_approvals ("
        "  id           BIGSERIAL PRIMARY KEY,"
        "  customer_id  TEXT NOT NULL,"
        "  action       TEXT NOT NULL,"            # tool name: issue_refund | change_plan | ...
        "  args         JSONB NOT NULL DEFAULT '{}',"
        "  requested_by TEXT NOT NULL,"            # the customer_id of the requester
        "  status       TEXT NOT NULL DEFAULT 'pending'," # pending | approved | rejected
        "  result       TEXT,"
        "  created_at   TIMESTAMPTZ NOT NULL DEFAULT now(),"
        "  resolved_at  TIMESTAMPTZ,"
        "  notified     BOOLEAN NOT NULL DEFAULT FALSE"  # has the customer been told the outcome?
        ")"
    )
    # Idempotent migration for tables created before `notified` existed.
    _run("ALTER TABLE pending_approvals ADD COLUMN IF NOT EXISTS notified BOOLEAN NOT NULL DEFAULT FALSE")


# ---------------------------------------------------------------------------
# Read operations
# ---------------------------------------------------------------------------

def find_customers_by_name(name: str, limit: int = 10) -> list[dict]:
    """Case-insensitive partial match on customer name (admin lookup)."""
    rows = _q(
        "SELECT id, name, email, plan, status, monthly_charge, seats "
        "FROM customers WHERE name ILIKE %s ORDER BY name LIMIT %s",
        (f"%{name}%", limit),
    )
    return [dict(r) for r in rows]


def list_customers_by_plan(plan: str, limit: int = 50) -> list[dict]:
    """Case-insensitive exact match on plan name (admin reporting)."""
    rows = _q(
        "SELECT id, name, email, plan, status, monthly_charge, seats "
        "FROM customers WHERE plan ILIKE %s ORDER BY name LIMIT %s",
        (plan, limit),
    )
    return [dict(r) for r in rows]


def get_customer(customer_id: str) -> dict:
    rows = _q("SELECT * FROM customers WHERE id = %s", (customer_id,))
    if not rows:
        return {"name": "Unknown", "plan": "Free", "monthly_charge": 0.0,
                "seats": 1, "status": "active", "payment_method": None,
                "email": "", "joined_date": ""}
    return dict(rows[0])


def get_invoices(customer_id: str, limit: int = 50) -> list[dict]:
    rows = _q(
        "SELECT * FROM invoices WHERE customer_id = %s ORDER BY date DESC LIMIT %s",
        (customer_id, limit),
    )
    return [dict(r) for r in rows]


def get_plan(customer_id: str) -> str:
    rows = _q("SELECT plan FROM customers WHERE id = %s", (customer_id,))
    return rows[0]["plan"] if rows else "Free"


def get_plan_options() -> list[dict]:
    rows = _q("SELECT * FROM plans ORDER BY monthly_price")
    return [dict(r) for r in rows]


# ---------------------------------------------------------------------------
# Mutating operations — called only after HITL approval
# ---------------------------------------------------------------------------

def issue_refund(customer_id: str, amount: float) -> str:
    # Find the most recent invoice whose amount matches what's being refunded.
    rows = _q(
        "SELECT id, amount FROM invoices WHERE customer_id = %s AND status != 'refunded' "
        "ORDER BY date DESC LIMIT 10",
        (customer_id,),
    )
    target_id = None
    for r in rows:
        if abs(float(r["amount"]) - amount) < 0.01:
            target_id = r["id"]
            break
    # Fall back to most recent if no exact match.
    if not target_id and rows:
        target_id = rows[0]["id"]

    if target_id:
        _run("UPDATE invoices SET status = 'refunded' WHERE id = %s", (target_id,))

    _log_event(customer_id, "refund",
               f"Refund of ${amount:.2f} issued" + (f" — invoice {target_id}" if target_id else ""),
               old_value=str(amount), new_value="refunded")
    return (
        f"Refund of ${amount:.2f} issued to customer {customer_id}"
        + (f" (invoice {target_id})" if target_id else "")
        + ". Funds will appear within 5-10 business days."
    )


def change_plan(customer_id: str, new_plan: str) -> str:
    plan_rows = _q("SELECT * FROM plans WHERE name = %s", (new_plan,))
    if not plan_rows:
        available = [r["name"] for r in _q("SELECT name FROM plans ORDER BY monthly_price")]
        return f"ERROR: '{new_plan}' is not a valid plan. Available: {', '.join(available)}."
    plan = dict(plan_rows[0])
    old_rows = _q("SELECT plan FROM customers WHERE id = %s", (customer_id,))
    old_plan = old_rows[0]["plan"] if old_rows else "Unknown"
    _run(
        "UPDATE customers SET plan = %s, monthly_charge = %s WHERE id = %s",
        (new_plan, plan["monthly_price"], customer_id),
    )
    _log_event(customer_id, "plan_change",
               f"Plan changed from {old_plan} to {new_plan}",
               old_value=old_plan, new_value=new_plan)
    return (
        f"Plan changed from {old_plan} to {new_plan} for customer {customer_id}. "
        f"New monthly charge: ${float(plan['monthly_price']):.2f}. "
        "Change takes effect immediately."
    )


def reactivate_account(customer_id: str) -> str:
    rows = _q("SELECT plan, status FROM customers WHERE id=%s", (customer_id,))
    if not rows:
        return f"ERROR: customer {customer_id} not found."
    old_status = rows[0]["status"]
    # Restore to Pro plan on reactivation (standard default); price comes from
    # the plans table so it can never drift from what's actually charged.
    plan_rows = _q("SELECT monthly_price FROM plans WHERE name = 'Pro'")
    price = float(plan_rows[0]["monthly_price"]) if plan_rows else 0.0
    _run(
        "UPDATE customers SET status='active', plan='Pro', monthly_charge=%s WHERE id=%s",
        (price, customer_id),
    )
    _log_event(customer_id, "reactivation",
               f"Account reactivated (was {old_status})",
               old_value=old_status, new_value="active")
    return (
        f"Account {customer_id} has been reactivated on the Pro plan (${price:.2f}/month). "
        "A confirmation email has been sent."
    )


def cancel_account(customer_id: str) -> str:
    rows = _q("SELECT plan FROM customers WHERE id=%s", (customer_id,))
    old_plan = rows[0]["plan"] if rows else "Unknown"
    _run(
        "UPDATE customers SET status='cancelled', plan='Cancelled', monthly_charge=0 WHERE id=%s",
        (customer_id,),
    )
    _log_event(customer_id, "cancellation",
               f"Account cancelled (was on {old_plan})",
               old_value=old_plan, new_value="Cancelled")
    return (
        f"Account {customer_id} has been cancelled. "
        "Data will be retained for 30 days, then permanently deleted. "
        "A confirmation email has been sent."
    )


# ---------------------------------------------------------------------------
# Approval queue — customers' risky actions wait here for an admin to decide
# ---------------------------------------------------------------------------
import json as _json

# Map an action name to the data_layer function that performs it.
_ACTION_FNS = {
    "issue_refund": lambda cid, a: issue_refund(cid, float(a.get("amount", 0))),
    "change_plan": lambda cid, a: change_plan(cid, a.get("new_plan", "")),
    "cancel_account": lambda cid, a: cancel_account(cid),
    "reactivate_account": lambda cid, a: reactivate_account(cid),
}


def enqueue_approval(customer_id: str, action: str, args: dict, requested_by: str) -> int:
    ensure_approvals_table()
    rows = _q(
        "INSERT INTO pending_approvals (customer_id, action, args, requested_by) "
        "VALUES (%s, %s, %s, %s) RETURNING id",
        (customer_id, action, _json.dumps(args), requested_by),
    )
    return rows[0]["id"]


def list_pending_approvals() -> list[dict]:
    ensure_approvals_table()
    rows = _q(
        "SELECT id, customer_id, action, args, requested_by, status, created_at "
        "FROM pending_approvals WHERE status = 'pending' ORDER BY created_at"
    )
    return [dict(r) for r in rows]


def resolve_approval(approval_id: int, decision: str) -> dict:
    """Admin approves/rejects a queued action. On approve, executes it now."""
    ensure_approvals_table()
    rows = _q("SELECT * FROM pending_approvals WHERE id = %s", (approval_id,))
    if not rows:
        return {"status": "error", "message": f"Approval {approval_id} not found."}
    item = dict(rows[0])
    if item["status"] != "pending":
        return {"status": "error", "message": f"Approval {approval_id} already {item['status']}."}

    if decision == "approve":
        fn = _ACTION_FNS.get(item["action"])
        args = item["args"] if isinstance(item["args"], dict) else _json.loads(item["args"])
        result = fn(item["customer_id"], args) if fn else f"Unknown action {item['action']}"
        _run(
            "UPDATE pending_approvals SET status='approved', result=%s, resolved_at=now() WHERE id=%s",
            (result, approval_id),
        )
        return {"status": "approved", "result": result}

    _run(
        "UPDATE pending_approvals SET status='rejected', result='Rejected by admin', "
        "resolved_at=now() WHERE id=%s",
        (approval_id,),
    )
    return {"status": "rejected", "result": "Rejected by admin"}


def _humanize_action(action: str) -> str:
    return {
        "issue_refund": "refund",
        "change_plan": "plan change",
        "cancel_account": "account cancellation",
        "reactivate_account": "account reactivation",
    }.get(action, action.replace("_", " "))


def _resolution_message(row: dict) -> str:
    what = _humanize_action(row["action"])
    if row["status"] == "approved":
        base = f"✅ Good news — your {what} request (#{row['id']}) was approved by our team."
        # Append the tool's own confirmation (e.g. "Account cust-0161 has been
        # reactivated…") when it isn't an internal error string.
        result = (row.get("result") or "").strip()
        if result and not result.upper().startswith("ERROR"):
            return f"{base} {result}"
        return base
    return (
        f"❌ Your {what} request (#{row['id']}) was reviewed and could not be approved. "
        "Let me know if you'd like help with an alternative."
    )


def peek_resolved_approvals(customer_id: str) -> list[dict]:
    """Resolved approvals this customer hasn't been notified about — WITHOUT marking them seen.

    Used by the polling endpoint / UI banner. Read-only so it can be called repeatedly.
    """
    ensure_approvals_table()
    rows = _q(
        "SELECT id, action, status, result FROM pending_approvals "
        "WHERE customer_id = %s AND status IN ('approved','rejected') AND notified = FALSE "
        "ORDER BY resolved_at",
        (customer_id,),
    )
    return [{**dict(r), "message": _resolution_message(dict(r))} for r in rows]


def consume_resolved_approvals(customer_id: str) -> list[dict]:
    """Resolved-but-unnotified approvals for this customer, marking them notified.

    Call once per customer turn so each resolution is surfaced exactly once.
    """
    ensure_approvals_table()
    rows = _q(
        "UPDATE pending_approvals SET notified = TRUE "
        "WHERE customer_id = %s AND status IN ('approved','rejected') AND notified = FALSE "
        "RETURNING id, action, status, result",
        (customer_id,),
    )
    return [{**dict(r), "message": _resolution_message(dict(r))} for r in rows]
