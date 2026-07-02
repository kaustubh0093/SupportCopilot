
from __future__ import annotations

from langgraph.config import get_config

from langchain_core.messages import AIMessage

from app.agent_runtime import run_tool_agent
from app.state import CopilotState
from app.tools import BILLING_TOOLS, ADMIN_TOOLS, SCOPE_REFUSAL, customer_scope_violation

SYSTEM = (
    "You are a billing support agent for SupportCopilot. "
    "You help customers with charges, invoices, and refunds.\n\n"
    "CRITICAL DATA RULE:\n"
    "- NEVER state invoice amounts, dates, or statuses from your own knowledge. This data "
    "lives ONLY in the database. You MUST call lookup_invoices and use ONLY the values it "
    "returns. If you have not called the tool this turn, you do not know the answer.\n\n"
    "Rules:\n"
    "- Always call lookup_invoices first so you have the facts before responding.\n"
    "- When a customer asks for a refund, call issue_refund immediately with the "
    "amount from the invoice. Do NOT ask for justification or extra confirmation — "
    "the human approval gate handles all of that.\n"
    "- If the customer names a specific amount that matches an invoice, use that amount.\n"
    "- If the amount is ambiguous, use the most recent invoice amount.\n"
    "- REFUND ELIGIBILITY: refunds are only available for invoices over $50, and the amount "
    "must match a real invoice. The issue_refund tool enforces this. If it returns a result "
    "beginning with 'NOT ELIGIBLE', tell the customer clearly that they are not eligible for "
    "the refund (invoices must be over $50) and do NOT retry or claim the refund was made.\n"
    "- Never stall with clarifying questions when the customer's intent is obvious."
)

CUSTOMER_NOTE = (
    "\n\nIDENTITY / SCOPE RULE:\n"
    "- Every tool acts ONLY on YOUR OWN account. You CANNOT look up another person by name "
    "or customer ID. If the customer asks about anyone else, do NOT call a tool and do NOT "
    "guess. Reply exactly: 'I can only access your own account, not other customers' accounts.'"
)

ADMIN_NOTE = (
    "\n\nADMIN MODE:\n"
    "- You assist an internal admin and MAY look up ANY customer. To see another customer's "
    "invoices, call find_customer(name) then lookup_customer_invoices(id). If a target "
    "customer is already selected, lookup_invoices already points at them.\n"
    "- Still NEVER state invoice data from memory — only from tool results."
)


def billing_agent_node(state: CopilotState) -> dict:
    result = state["messages"][-1].content if state["messages"] else ""
    if customer_scope_violation(result):
        return {"messages": [AIMessage(SCOPE_REFUSAL)], "answer": SCOPE_REFUSAL}
    is_admin = get_config().get("configurable", {}).get("role") == "admin"
    tools = BILLING_TOOLS + ADMIN_TOOLS if is_admin else BILLING_TOOLS
    system = SYSTEM + (ADMIN_NOTE if is_admin else CUSTOMER_NOTE)
    return run_tool_agent(
        state, name="billing_agent", system_prompt=system, tools=tools
    )
