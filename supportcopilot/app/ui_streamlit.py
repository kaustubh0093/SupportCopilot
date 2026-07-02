
from __future__ import annotations

import os
import uuid

import requests
import streamlit as st

API_URL = os.environ.get("API_URL", "http://localhost:8000")

st.set_page_config(page_title="SupportCopilot", page_icon="🛟", layout="centered")


# --- API calls ------------------------------------------------------------
def api_post(path: str, payload: dict) -> dict:
    try:
        resp = requests.post(f"{API_URL}{path}", json=payload, timeout=120)
        resp.raise_for_status()
        return resp.json()
    except requests.RequestException as exc:
        return {"status": "error", "error": str(exc)}


def api_get(path: str, params: dict | None = None) -> dict:
    try:
        resp = requests.get(f"{API_URL}{path}", params=params or {}, timeout=30)
        resp.raise_for_status()
        return resp.json()
    except requests.RequestException as exc:
        return {"error": str(exc)}


# --- session setup --------------------------------------------------------
# State is kept per-role so switching between Customer and Admin does not
# wipe the other view's conversation. Each role gets its own thread_id,
# history and pending interrupt.
def _blank_role_state() -> dict:
    return {
        "thread_id": f"thread-{uuid.uuid4().hex[:8]}",
        "history": [],
        "pending_interrupt": None,
    }


if "roles" not in st.session_state:
    st.session_state.roles = {
        "Customer": _blank_role_state(),
        "Admin": _blank_role_state(),
    }


def role_state() -> dict:
    """Per-role state bucket for the currently selected view."""
    return st.session_state.roles[st.session_state.get("active_role", "Customer")]


def reset_conversation():
    st.session_state.roles[st.session_state.active_role] = _blank_role_state()


def handle_response(data: dict):
    rs = role_state()
    status = data.get("status")
    if status == "approval_required":
        rs["pending_interrupt"] = data["interrupt"]
    elif status == "answer":
        rs["history"].append(("assistant", data["answer"]))
    elif status == "error":
        rs["history"].append(("assistant", f"⚠️ Backend error: {data['error']}"))


# --- role selector --------------------------------------------------------
with st.sidebar:
    st.subheader("Role")
    # Switching roles no longer resets state — each role keeps its own
    # conversation in st.session_state.roles.
    page = st.radio("View as", ["Customer", "Admin"], index=0, key="active_role")
    st.text_input("Thread ID", value=role_state()["thread_id"], disabled=True)
    st.text_input("API URL", value=API_URL, disabled=True)
    if st.button("🆕 New conversation"):
        reset_conversation()
        st.rerun()


# ==========================================================================
# CUSTOMER PAGE — chat scoped to your own account only
# ==========================================================================
def render_chat(role: str, customer_id: str, target_customer_id: str | None = None):
    """Shared chat surface for customer and admin."""
    rs = role_state()
    for r, text in rs["history"]:
        with st.chat_message(r):
            st.markdown(text)

    # Pending inline approval (ADMIN ONLY — customers never see this).
    if rs["pending_interrupt"]:
        intr = rs["pending_interrupt"]
        with st.chat_message("assistant"):
            st.warning(f"🔐 **Approval needed:** {intr.get('prompt', 'Approve this action?')}")
            c1, c2 = st.columns(2)
            approve = c1.button("✅ Approve", use_container_width=True)
            reject = c2.button("❌ Reject", use_container_width=True)
        if approve or reject:
            payload = {
                "thread_id": rs["thread_id"],
                "customer_id": customer_id,
                "role": role,
                "target_customer_id": target_customer_id,
                "decision": "approve" if approve else "reject",
            }
            if "amount" in intr:
                payload["amount"] = intr["amount"]
            with st.spinner("Processing…"):
                data = api_post("/resume", payload)
            rs["pending_interrupt"] = None
            handle_response(data)
            st.rerun()

    prompt = st.chat_input("Ask a support question…",
                           disabled=bool(rs["pending_interrupt"]))
    if prompt:
        rs["history"].append(("user", prompt))
        with st.chat_message("user"):
            st.markdown(prompt)
        with st.chat_message("assistant"):
            with st.spinner("Thinking…"):
                data = api_post("/chat", {
                    "thread_id": rs["thread_id"],
                    "customer_id": customer_id,
                    "role": role,
                    "target_customer_id": target_customer_id,
                    "message": prompt,
                })
            handle_response(data)
        st.rerun()


if page == "Customer":
    st.title("🛟 SupportCopilot")
    st.caption("Customer view · you can only see your own account")
    with st.sidebar:
        st.markdown("---")
        customer_id = st.text_input("Your customer ID", value="cust-0003")
        st.markdown(
            "**Try:**\n"
            "- _What plan am I on?_\n"
            "- _Show my invoices_\n"
            "- _How do I reset my password?_\n"
            "- _I was double charged, I want a refund_ (goes to admin)\n"
        )
    render_chat(role="customer", customer_id=customer_id)


# ==========================================================================
# ADMIN PAGE — look up any customer + approve queued requests
# ==========================================================================
else:
    st.title("🛠️ SupportCopilot — Admin")
    st.caption("Admin view · query any customer · approve customer requests")

    with st.sidebar:
        st.markdown("---")
        admin_id = st.text_input("Admin ID", value="admin")
        st.markdown("**Target customer** (optional)")
        search = st.text_input("Search by name")
        target = st.session_state.get("admin_target", "")
        if search:
            res = api_get("/admin/customers", {"name": search})
            for c in res.get("customers", [])[:10]:
                if st.button(f"{c['id']} · {c['name']} ({c['plan']})", key=c["id"]):
                    st.session_state.admin_target = c["id"]
                    st.rerun()
        target = st.text_input("Selected target customer ID",
                               value=st.session_state.get("admin_target", ""))
        st.session_state.admin_target = target

    tab_chat, tab_approvals = st.tabs(["💬 Chat", "🔐 Pending approvals"])

    with tab_chat:
        st.info(
            "Ask about any customer by name (e.g. *what plan is Daniel Davis on?*) "
            "or set a target customer in the sidebar and ask about *this customer*."
        )
        render_chat(role="admin", customer_id=admin_id,
                    target_customer_id=target or None)

    with tab_approvals:
        if st.button("🔄 Refresh"):
            st.rerun()
        data = api_get("/admin/approvals")
        approvals = data.get("approvals", [])
        if not approvals:
            st.success("No pending approvals.")
        for a in approvals:
            with st.container(border=True):
                st.markdown(
                    f"**#{a['id']} · {a['action']}** — customer `{a['customer_id']}` "
                    f"(requested by `{a['requested_by']}`)"
                )
                st.json(a.get("args", {}))
                c1, c2 = st.columns(2)
                if c1.button("✅ Approve", key=f"ap{a['id']}", use_container_width=True):
                    r = api_post(f"/admin/approvals/{a['id']}", {"decision": "approve"})
                    st.success(r.get("result", r))
                    st.rerun()
                if c2.button("❌ Reject", key=f"rj{a['id']}", use_container_width=True):
                    r = api_post(f"/admin/approvals/{a['id']}", {"decision": "reject"})
                    st.warning(r.get("result", r))
                    st.rerun()
