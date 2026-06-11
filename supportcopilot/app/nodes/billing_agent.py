
from __future__ import annotations

from app.agent_runtime import run_tool_agent
from app.state import CopilotState
from app.tools import BILLING_TOOLS

SYSTEM = (
    "You are a billing support agent for SupportCopilot. "
    "You help customers with charges, invoices, and refunds.\n\n"
    "Rules:\n"
    "- Always call lookup_invoices first so you have the facts before responding.\n"
    "- When a customer asks for a refund, call issue_refund immediately with the "
    "amount from the invoice. Do NOT ask for justification or extra confirmation — "
    "the human approval gate handles all of that.\n"
    "- If the customer names a specific amount that matches an invoice, use that amount.\n"
    "- If the amount is ambiguous, use the most recent invoice amount.\n"
    "- Never stall with clarifying questions when the customer's intent is obvious."
)


def billing_agent_node(state: CopilotState) -> dict:
    return run_tool_agent(
        state, name="billing_agent", system_prompt=SYSTEM, tools=BILLING_TOOLS
    )
