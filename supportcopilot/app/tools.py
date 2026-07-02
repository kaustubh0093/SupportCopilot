"""Tools for the customer support agent (NB 04, 08)."""
from __future__ import annotations

from langchain_core.tools import tool
from langgraph.config import get_config

from app import data_layer


def _cfg() -> dict:
    try:
        return get_config()["configurable"]
    except Exception:  # noqa: BLE001 - outside a graph run (e.g. unit test)
        return {}


def _role() -> str:
    return _cfg().get("role", "customer")


def _customer_id() -> str:
    """The customer the tools act on.

    - customer role: always their own logged-in id (cannot target others).
    - admin role: the target_customer_id they're inspecting, else their own.
    """
    cfg = _cfg()
    own = cfg.get("customer_id", "demo")
    if _role() == "admin":
        return cfg.get("target_customer_id") or own
    return own


def _is_admin() -> bool:
    return _role() == "admin"


import re as _re

_CUST_ID_RE = _re.compile(r"\bcust-\d{3,}\b", _re.IGNORECASE)
SCOPE_REFUSAL = "I can only access your own account, not other customers' accounts."


def customer_scope_violation(message: str) -> bool:
    """True if a CUSTOMER-role message is asking about a different customer.

    Deterministic guard so identity isolation doesn't depend on the LLM obeying
    the prompt. Admins are never blocked.
    """
    if _is_admin():
        return False
    own_id = _cfg().get("customer_id", "demo")
    # 1) Any cust-id mentioned that isn't theirs.
    for m in _CUST_ID_RE.findall(message):
        if m.lower() != own_id.lower():
            return True
    # 2) A different customer's full name that resolves in the DB.
    own_name = (data_layer.get_customer(own_id).get("name") or "").lower()
    # Look for two capitalised words (a plausible person name) not equal to own name.
    for first, last in _re.findall(r"\b([A-Z][a-z]+)\s+([A-Z][a-z]+)\b", message):
        cand = f"{first} {last}"
        if cand.lower() == own_name:
            continue
        if data_layer.find_customers_by_name(cand, limit=1):
            return True
    return False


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


# Refund policy: a refund is only allowed when the requested amount matches a
# real, non-refunded invoice on the account AND that invoice is over this
# threshold. Checked here (not just in the prompt) so eligibility is enforced
# deterministically and BEFORE the human-approval gate is ever reached.
REFUND_MIN_INVOICE = 50.0


@tool
def issue_refund(amount: float, reason: str) -> str:
    """Issue a refund to the customer. RISKY: requires human approval.

    Only invoices over $50 are refundable, and the amount must match one of the
    customer's actual invoices. If no such invoice exists, the customer is told
    they are not eligible and no approval is requested.

    Args:
        amount: refund amount in dollars.
        reason: short justification for the refund (for the audit trail).
    """
    cid = _customer_id()
    invoices = data_layer.get_invoices(cid, limit=50)

    # An invoice is refundable if it isn't already refunded, matches the
    # requested amount (to the cent), and is over the threshold.
    def _matches(inv: dict) -> bool:
        try:
            amt = float(inv["amount"])
        except (KeyError, TypeError, ValueError):
            return False
        return (
            str(inv.get("status", "")).lower() != "refunded"
            and abs(amt - float(amount)) < 0.01
            and amt > REFUND_MIN_INVOICE
        )

    if not any(_matches(inv) for inv in invoices):
        return (
            f"NOT ELIGIBLE: This account has no refundable invoice of ${float(amount):.2f}. "
            f"Refunds are only available for invoices over ${REFUND_MIN_INVOICE:.0f}, "
            "and the amount must match an existing charge. Tell the customer they are "
            "not eligible for this refund and do NOT attempt the refund."
        )

    result = data_layer.issue_refund(cid, amount)
    return f"{result} (reason: {reason})"


# --- ACCOUNT -------------------------------------------------------------
@tool
def get_account_plan() -> str:
    """Return the logged-in customer's subscription plan, monthly cost, seats, and payment method.

    Always returns data for the CURRENT customer only — it cannot fetch anyone else.
    """
    cid = _customer_id()
    cust = data_layer.get_customer(cid)
    pm = cust.get("payment_method") or "none on file"
    owner = "the customer you selected" if _is_admin() else "YOUR account"
    return (
        f"(This data belongs to {owner}: {cid} — {cust.get('name','Unknown')}. "
        f"Do not attribute it to anyone else.) "
        f"Plan: {cust['plan']}, ${float(cust['monthly_charge']):.2f}/month. "
        f"Seats: {cust.get('seats', 1)}. "
        f"Status: {cust.get('status', 'active')}. "
        f"Payment method: {pm}. "
        f"Member since: {cust.get('joined_date', 'unknown')}."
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


# --- ADMIN-ONLY lookups (query any customer) ------------------------------
@tool
def find_customer(name: str) -> str:
    """ADMIN ONLY. Find customers by (partial) name. Returns their id, plan, and status.

    Use this to resolve a person's name to a customer id before looking up their
    account or invoices.

    Args:
        name: full or partial customer name, e.g. 'Daniel Davis'.
    """
    if not _is_admin():
        return "PERMISSION DENIED: only an admin can look up other customers."
    matches = data_layer.find_customers_by_name(name)
    if not matches:
        return f"No customer found matching '{name}'."
    return "\n".join(
        f"- {m['id']}: {m['name']} ({m['email']}) — {m['plan']} plan, {m['status']}, "
        f"${float(m['monthly_charge']):.2f}/mo, {m['seats']} seats"
        for m in matches
    )


@tool
def list_customers_by_plan(plan: str, limit: int = 50) -> str:
    """ADMIN ONLY. List all customers currently on a given subscription plan.

    Use this for roster/reporting questions like 'who is on the Free plan?' or
    'list all Enterprise customers'.

    Args:
        plan: exact plan name, e.g. 'Free', 'Pro', 'Enterprise'.
        limit: max number of customers to return. Default 50.
    """
    if not _is_admin():
        return "PERMISSION DENIED: only an admin can list customers by plan."
    matches = data_layer.list_customers_by_plan(plan, limit=limit)
    if not matches:
        return f"No customers found on the '{plan}' plan."
    header = f"{len(matches)} customer(s) on the '{plan}' plan:"
    body = "\n".join(
        f"- {m['id']}: {m['name']} ({m['email']}) — {m['status']}, "
        f"${float(m['monthly_charge']):.2f}/mo, {m['seats']} seats"
        for m in matches
    )
    return f"{header}\n{body}"


@tool
def get_customer_account(customer_id: str) -> str:
    """ADMIN ONLY. Get a specific customer's plan, cost, seats, status, and payment method by id.

    Args:
        customer_id: the customer id, e.g. 'cust-0008'.
    """
    if not _is_admin():
        return "PERMISSION DENIED: only an admin can view other customers' accounts."
    c = data_layer.get_customer(customer_id)
    pm = c.get("payment_method") or "none on file"
    return (
        f"{customer_id} — {c.get('name','?')}: Plan {c['plan']}, "
        f"${float(c['monthly_charge']):.2f}/month, {c.get('seats',1)} seats, "
        f"status {c.get('status','active')}, payment: {pm}."
    )


@tool
def lookup_customer_invoices(customer_id: str, limit: int = 10) -> str:
    """ADMIN ONLY. List a specific customer's recent invoices by id.

    Args:
        customer_id: the customer id, e.g. 'cust-0008'.
        limit: how many invoices to return (most recent first). Default 10.
    """
    if not _is_admin():
        return "PERMISSION DENIED: only an admin can view other customers' invoices."
    invoices = data_layer.get_invoices(customer_id, limit=limit)
    if not invoices:
        return f"No invoices found for {customer_id}."
    return "\n".join(
        f"- {i['id']} ({i.get('date','?')}): ${float(i['amount']):.2f} — {i['status']} | {i.get('description','')}"
        for i in invoices
    )



# --- registries ----------------------------------------------------------
ADMIN_TOOLS = [find_customer, list_customers_by_plan, get_customer_account, lookup_customer_invoices]
BILLING_TOOLS = [lookup_invoices, issue_refund]
ACCOUNT_TOOLS = [get_account_plan, list_available_plans, change_plan, cancel_account, reactivate_account]

# Tools whose execution must be gated by human approval. Keyed by tool name.
RISKY_TOOLS: dict[str, str] = {
    "issue_refund": "Approve issuing this refund?",
    "change_plan": "Approve changing the customer's plan?",
    "cancel_account": "Approve cancelling this account?",
    "reactivate_account": "Approve reactivating this account?",
}
