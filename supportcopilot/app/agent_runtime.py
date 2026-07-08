from __future__ import annotations

from typing import Sequence

from langchain_core.messages import AIMessage, SystemMessage, ToolMessage
from langchain_core.tools import BaseTool
from langgraph.config import get_store

from app.config import settings
from app.context import customer_id as _customer_id, is_admin as _is_admin, requester_id
from app.llm import get_llm
from app.logger import agent_log as log
from app.memory import build_memory_block, get_policy, save_episode
from app.state import CopilotState
from app.tools import RISKY_TOOLS, SCOPE_REFUSAL, customer_scope_violation


def _run_tool(tool: BaseTool, args: dict) -> str:
    try:
        result = str(tool.invoke(args))
        log.debug("── TOOL ── %s args=%s result_len=%d", tool.name, args, len(result))
        return result
    except Exception as exc:  # noqa: BLE001 - surface the error to the agent
        log.warning("── TOOL ── %s FAILED: %s", tool.name, exc)
        return f"ERROR running {tool.name}: {exc}"


def run_tool_agent(
    state: CopilotState,
    *,
    name: str,
    system_prompt: str,
    tools: Sequence[BaseTool],
) -> dict:
    """Drive a bounded ReAct loop and return the messages to append to state.

    Returns ``{"messages": [...], "answer": <final text>}`` — the same shape the
    rest of the graph expects, so finalize/summarize work unchanged.
    """
    store = get_store()
    customer_id = _customer_id()
    by_name = {t.name: t for t in tools}
    llm = get_llm("strong").bind_tools(list(tools))

    last_human = next(
        (m.content for m in reversed(state["messages"]) if m.type == "human"), ""
    )
    memory_block = build_memory_block(store, customer_id, last_human)
    policy = get_policy(store)
    sys = SystemMessage(
        f"{system_prompt}\n\n"
        f"Behaviour policy: {policy}\n\n"
        f"{memory_block}\n\n"
        "Use the tools when an action or lookup is needed. When you have enough "
        "information, reply to the customer directly with a clear, concise answer. "
        "Never claim an action (refund, plan change, cancellation) is done unless a "
        "tool result confirms it.\n"
        "Do NOT invent procedural or how-to instructions (e.g. UI steps, menu names, "
        "button labels, field names), NOR any policy facts, timeframes, or numbers — "
        "such as how many days a refund takes, refund/cancellation windows, or eligibility "
        "rules. Those live ONLY in the knowledge base, which you cannot access. You do not "
        "have access to the product UI or the knowledge base. If the customer asks HOW to do "
        "something, or about a policy/timeframe you cannot confirm from a tool result, say "
        "exactly: 'I don't have those details here — let me route you to the right place.' "
        "and do not guess or quote any numbers."
    )

    log.info("── AGENT START ── name=%s customer=%s query=%r tools=%s",
             name, customer_id, last_human[:100], [t.name for t in tools])

    convo: list = [sys] + list(state["messages"])
    new_messages: list = []
    did_risky = False

    for step in range(settings.max_agent_steps):
        log.info("── AGENT STEP %d/%d ── name=%s", step + 1, settings.max_agent_steps, name)
        ai: AIMessage = llm.invoke(convo)
        convo.append(ai)
        new_messages.append(ai)

        if not ai.tool_calls:
            answer = ai.content or "I've completed that for you."
            log.info("── AGENT DONE ── name=%s steps=%d answer=%r",
                     name, step + 1, answer[:120])
            if did_risky:
                _save_episode_safe(store, customer_id, answer)
            return {"messages": new_messages, "answer": answer}

        log.info("── AGENT TOOLS ── name=%s step=%d calls=%s",
                 name, step + 1, [c["name"] for c in ai.tool_calls])

        for call in ai.tool_calls:
            tname, targs, tid = call["name"], dict(call.get("args", {})), call["id"]
            tool = by_name.get(tname)

            if tool is None:
                log.error("── AGENT ── unknown tool %r requested by %s", tname, name)
                obs = f"ERROR: unknown tool '{tname}'."
            elif tname in RISKY_TOOLS:
                if _is_admin():
                    # Admins are read-only: cannot perform or approve customer mutations.
                    log.info("── AGENT ── risky tool=%s (admin) → denied, read-only role", tname)
                    obs = (
                        "PERMISSION DENIED: admins have read-only access and cannot "
                        f"perform '{tname}'. Do not attempt this action; tell the admin "
                        "they can only view account information, not modify it."
                    )
                else:
                    # Customer can't self-approve — queue it for an admin.
                    from app import data_layer
                    aid = data_layer.enqueue_approval(customer_id, tname, targs, requester_id())
                    log.info("── AGENT ── risky tool=%s (customer) → queued approval id=%d",
                             tname, aid)
                    obs = (
                        f"This action requires admin approval and has been submitted "
                        f"for review (request #{aid}). Tell the customer their request "
                        f"(#{aid}) was submitted and an admin will review it shortly. "
                        f"Do NOT claim the action is done."
                    )
            else:
                obs = _run_tool(tool, targs)

            tmsg = ToolMessage(content=obs, tool_call_id=tid, name=tname)
            convo.append(tmsg)
            new_messages.append(tmsg)

    log.warning("── AGENT CAP HIT ── name=%s step_cap=%d", name, settings.max_agent_steps)
    final = get_llm("strong").invoke(
        convo + [SystemMessage("Stop using tools. Give the customer your best final answer now.")]
    )
    new_messages.append(final)
    if did_risky:
        _save_episode_safe(store, customer_id, final.content)
    return {"messages": new_messages, "answer": final.content}


def _save_episode_safe(store, customer_id: str, summary: str) -> None:
    try:
        save_episode(store, customer_id, summary[:500])
    except Exception:  # noqa: BLE001
        pass


def build_tool_agent_node(
    *,
    name: str,
    system: str,
    customer_note: str,
    admin_note: str,
    base_tools: Sequence[BaseTool],
    admin_tools: Sequence[BaseTool],
):
    """Build a worker node: scope-check → pick tools/prompt by role → run_tool_agent.

    account_agent and billing_agent are identical apart from their prompts and
    tool lists, so both are built from this one factory.
    """

    def node(state: CopilotState) -> dict:
        last = state["messages"][-1].content if state["messages"] else ""
        if customer_scope_violation(last):
            return {"messages": [AIMessage(SCOPE_REFUSAL)], "answer": SCOPE_REFUSAL}
        admin = _is_admin()
        tools = list(base_tools) + list(admin_tools) if admin else list(base_tools)
        prompt = system + (admin_note if admin else customer_note)
        return run_tool_agent(state, name=name, system_prompt=prompt, tools=tools)

    return node
