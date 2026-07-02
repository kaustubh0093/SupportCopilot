from __future__ import annotations

import json
from typing import Sequence

from langchain_core.messages import AIMessage, SystemMessage, ToolMessage
from langchain_core.tools import BaseTool
from langgraph.config import get_config, get_store
from langgraph.types import interrupt

from app.config import settings
from app.llm import get_llm
from app.logger import agent_log as log, hitl_log as hlog
from app.memory import build_memory_block, get_policy, save_episode
from app.state import CopilotState
from app.tools import RISKY_TOOLS


def _customer_id() -> str:
    """Target customer for actions: admins may act on target_customer_id."""
    cfg = get_config()["configurable"]
    own = cfg.get("customer_id", "demo")
    if cfg.get("role") == "admin":
        return cfg.get("target_customer_id") or own
    return own


def _is_admin() -> bool:
    return get_config()["configurable"].get("role") == "admin"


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
                    # Admin approves inline via the interrupt gate.
                    log.info("── AGENT ── risky tool=%s (admin) → inline HITL gate", tname)
                    obs, ran = _gated_execute(tool, tname, targs, customer_id)
                    did_risky = did_risky or ran
                else:
                    # Customer can't self-approve — queue it for an admin.
                    from app import data_layer
                    requester = get_config()["configurable"].get("customer_id", "demo")
                    aid = data_layer.enqueue_approval(customer_id, tname, targs, requester)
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


def _gated_execute(
    tool: BaseTool, tname: str, targs: dict, customer_id: str
) -> tuple[str, bool]:
    """Pause for human approval, then run the risky tool (or report rejection).

    Returns ``(observation_text, executed?)``.
    """
    hlog.info("── HITL GATE ── action=%s customer=%s args=%s → WAITING FOR APPROVAL",
              tname, customer_id, json.dumps(targs))
    approval = interrupt(
        {
            "type": "approval_required",
            "action": tname,
            "customer_id": customer_id,
            "args": targs,
            "prompt": RISKY_TOOLS[tname] + f" (args: {json.dumps(targs)})",
        }
    )
    if isinstance(approval, dict):
        decision = approval.get("decision", "reject")
        if approval.get("args"):
            targs = {**targs, **approval["args"]}
        elif "amount" in approval and "amount" in targs:
            targs["amount"] = approval["amount"]
    else:
        decision = str(approval)

    hlog.info("── HITL RESUME ── action=%s decision=%s final_args=%s",
              tname, decision, json.dumps(targs))

    if decision == "approve":
        hlog.info("── HITL APPROVED ── executing %s", tname)
        return _run_tool(tool, targs), True

    hlog.warning("── HITL REJECTED ── action=%s was NOT executed", tname)
    return (
        f"Human REJECTED the '{tname}' action. Do not perform it; "
        "explain to the customer that you can't proceed and offer alternatives.",
        False,
    )


def _save_episode_safe(store, customer_id: str, summary: str) -> None:
    try:
        save_episode(store, customer_id, summary[:500])
    except Exception:  # noqa: BLE001
        pass
