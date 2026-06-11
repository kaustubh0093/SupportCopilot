
from __future__ import annotations

import sqlite3
import threading
from pathlib import Path

from app.config import settings

_DB_PATH = Path(settings.data_dir) / "business.db"
_local = threading.local()


def _conn() -> sqlite3.Connection:
    """Return a thread-local connection (SQLite is not thread-safe to share)."""
    if not hasattr(_local, "conn") or _local.conn is None:
        if not _DB_PATH.exists():
            raise RuntimeError(
                f"Business database not found at {_DB_PATH}. "
                "Run: python scripts/init_db.py"
            )
        conn = sqlite3.connect(str(_DB_PATH), check_same_thread=False)
        conn.row_factory = sqlite3.Row   # rows accessible by column name
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA foreign_keys=ON")
        _local.conn = conn
    return _local.conn


def _q(sql: str, params: tuple = ()) -> list[sqlite3.Row]:
    return _conn().execute(sql, params).fetchall()


def _run(sql: str, params: tuple = ()) -> None:
    conn = _conn()
    conn.execute(sql, params)
    conn.commit()


def _log_event(customer_id: str, event_type: str, detail: str,
               old_value: str = None, new_value: str = None) -> None:
    _run(
        "INSERT INTO account_events (customer_id, event_type, detail, old_value, new_value) "
        "VALUES (?, ?, ?, ?, ?)",
        (customer_id, event_type, detail, old_value, new_value),
    )


# ---------------------------------------------------------------------------
# Read operations
# ---------------------------------------------------------------------------

def get_customer(customer_id: str) -> dict:
    rows = _q("SELECT * FROM customers WHERE id = ?", (customer_id,))
    if not rows:
        return {"name": "Unknown", "plan": "Free", "monthly_charge": 0.0,
                "seats": 1, "status": "active", "payment_method": None,
                "email": "", "joined_date": ""}
    return dict(rows[0])


def get_invoices(customer_id: str, limit: int = 50) -> list[dict]:
    rows = _q(
        "SELECT * FROM invoices WHERE customer_id = ? ORDER BY date DESC LIMIT ?",
        (customer_id, limit),
    )
    return [dict(r) for r in rows]


def get_plan(customer_id: str) -> str:
    rows = _q("SELECT plan FROM customers WHERE id = ?", (customer_id,))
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
        "SELECT id, amount FROM invoices WHERE customer_id = ? AND status != 'refunded' "
        "ORDER BY date DESC LIMIT 10",
        (customer_id,),
    )
    target_id = None
    for r in rows:
        if abs(r["amount"] - amount) < 0.01:
            target_id = r["id"]
            break
    # Fall back to most recent if no exact match.
    if not target_id and rows:
        target_id = rows[0]["id"]

    if target_id:
        _run("UPDATE invoices SET status = 'refunded' WHERE id = ?", (target_id,))

    _log_event(customer_id, "refund",
               f"Refund of ${amount:.2f} issued" + (f" — invoice {target_id}" if target_id else ""),
               old_value=str(amount), new_value="refunded")
    return (
        f"Refund of ${amount:.2f} issued to customer {customer_id}"
        + (f" (invoice {target_id})" if target_id else "")
        + ". Funds will appear within 5-10 business days."
    )


def change_plan(customer_id: str, new_plan: str) -> str:
    plan_rows = _q("SELECT * FROM plans WHERE name = ?", (new_plan,))
    if not plan_rows:
        available = [r["name"] for r in _q("SELECT name FROM plans ORDER BY monthly_price")]
        return f"ERROR: '{new_plan}' is not a valid plan. Available: {', '.join(available)}."
    plan = dict(plan_rows[0])
    old_rows = _q("SELECT plan FROM customers WHERE id = ?", (customer_id,))
    old_plan = old_rows[0]["plan"] if old_rows else "Unknown"
    _run(
        "UPDATE customers SET plan = ?, monthly_charge = ? WHERE id = ?",
        (new_plan, plan["monthly_price"], customer_id),
    )
    _log_event(customer_id, "plan_change",
               f"Plan changed from {old_plan} to {new_plan}",
               old_value=old_plan, new_value=new_plan)
    return (
        f"Plan changed from {old_plan} to {new_plan} for customer {customer_id}. "
        f"New monthly charge: ${plan['monthly_price']:.2f}. "
        "Change takes effect immediately."
    )


def reactivate_account(customer_id: str) -> str:
    rows = _q("SELECT plan, status FROM customers WHERE id=?", (customer_id,))
    if not rows:
        return f"ERROR: customer {customer_id} not found."
    old_status = rows[0]["status"]
    # Restore to Pro plan on reactivation (standard default).
    _run(
        "UPDATE customers SET status='active', plan='Pro', monthly_charge=29.0 WHERE id=?",
        (customer_id,),
    )
    _log_event(customer_id, "reactivation",
               f"Account reactivated (was {old_status})",
               old_value=old_status, new_value="active")
    return (
        f"Account {customer_id} has been reactivated on the Pro plan ($29.00/month). "
        "A confirmation email has been sent."
    )


def cancel_account(customer_id: str) -> str:
    rows = _q("SELECT plan FROM customers WHERE id=?", (customer_id,))
    old_plan = rows[0]["plan"] if rows else "Unknown"
    _run(
        "UPDATE customers SET status='cancelled', plan='Cancelled', monthly_charge=0 WHERE id=?",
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
