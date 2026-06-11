"""Tools for the customer support agent (NB 04, 08)."""
from __future__ import annotations

from langchain_core.tools import tool
from langgraph.config import get_config

from app import data_layer


def _customer_id() -> str:
    try:
        return get_config()["configurable"].get("customer_id", "demo")
    except Exception:  # noqa: BLE001 - outside a graph run (e.g. unit test)
        return "demo"


# --- BILLING -------------------------------------------------------------
@tool
def lookup_invoices(limit: int = 10) -> str:
    """List the customer's recent invoices with amounts, dates, and status.

    Args:
        limit: how many invoices to return (most recent first). Default 10.
    """
    invoices = data_layer.get_invoices(_customer_id(), limit=limit)
    if not invoices:
        return "No invoices found on this account."
    return "\n".join(
        f"- {i['id']} ({i.get('date','?')}): ${i['amount']:.2f} — {i['status']} | {i.get('description','')}"
        for i in invoices
    )


@tool
def issue_refund(amount: float, reason: str) -> str:
    """Issue a refund to the customer. RISKY: requires human approval.

    Args:
        amount: refund amount in dollars.
        reason: short justification for the refund (for the audit trail).
    """
    result = data_layer.issue_refund(_customer_id(), amount)
    return f"{result} (reason: {reason})"


# --- ACCOUNT -------------------------------------------------------------
@tool
def get_account_plan() -> str:
    """Return the customer's current subscription plan, monthly cost, seats, and payment method."""
    cust = data_layer.get_customer(_customer_id())
    pm = cust.get("payment_method") or "none on file"
    return (
        f"Plan: {cust['plan']}, ${cust['monthly_charge']:.2f}/month. "
        f"Seats: {cust.get('seats', 1)}. "
        f"Status: {cust.get('status', 'active')}. "
        f"Payment method: {pm}. "
        f"Member since: {cust.get('joined', 'unknown')}."
    )


@tool
def list_available_plans() -> str:
    """List all available subscription plans with pricing, seat limits, and features."""
    plans = data_layer.get_plan_options()
    if not plans:
        return "No plans found."
    return "\n".join(
        f"- {p['name']}: ${p['monthly_price']:.2f}/month · {p['max_seats']} seats · {p['features']}"
        for p in plans
    )


@tool
def change_plan(new_plan: str) -> str:
    """Change the customer's subscription plan. RISKY: requires human approval.

    Args:
        new_plan: target plan name, e.g. 'Pro', 'Free', 'Enterprise'.
    """
    return data_layer.change_plan(_customer_id(), new_plan)


@tool
def cancel_account(confirm_reason: str) -> str:
    """Cancel/close the customer's account. RISKY: requires human approval.

    Args:
        confirm_reason: why the customer wants to cancel (for the audit trail).
    """
    result = data_layer.cancel_account(_customer_id())
    return f"{result} (reason: {confirm_reason})"


@tool
def reactivate_account() -> str:
    """Reactivate a previously cancelled or suspended account. RISKY: requires human approval."""
    return data_layer.reactivate_account(_customer_id())


# --- registries ----------------------------------------------------------
BILLING_TOOLS = [lookup_invoices, issue_refund]
ACCOUNT_TOOLS = [get_account_plan, list_available_plans, change_plan, cancel_account, reactivate_account]

# Tools whose execution must be gated by human approval. Keyed by tool name.
RISKY_TOOLS: dict[str, str] = {
    "issue_refund": "Approve issuing this refund?",
    "change_plan": "Approve changing the customer's plan?",
    "cancel_account": "Approve cancelling this account?",
    "reactivate_account": "Approve reactivating this account?",
}
