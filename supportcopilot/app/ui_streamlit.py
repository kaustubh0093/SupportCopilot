
from __future__ import annotations

import os
import uuid

import requests
import streamlit as st

API_URL = os.environ.get("API_URL", "http://localhost:8000")

st.set_page_config(page_title="SupportCopilot", page_icon="🛟", layout="centered")
st.title("🛟 SupportCopilot")
st.caption("LangGraph copilot · RAG + multi-agent + memory + HITL · via FastAPI")


# --- session setup --------------------------------------------------------
if "thread_id" not in st.session_state:
    st.session_state.thread_id = f"thread-{uuid.uuid4().hex[:8]}"
if "history" not in st.session_state:
    st.session_state.history = []          # list[(role, text)]
if "pending_interrupt" not in st.session_state:
    st.session_state.pending_interrupt = None

with st.sidebar:
    st.subheader("Session")
    customer_id = st.selectbox(
        "Customer", ["demo", "cust-001", "cust-002","cust-003", "cust-004", "cust-005"], index=0,
        help="Scopes long-term memory. Each customer has separate memories.",
    )
    st.text_input("Thread ID", value=st.session_state.thread_id, disabled=True)
    st.text_input("API URL", value=API_URL, disabled=True)
    if st.button("🆕 New conversation"):
        st.session_state.thread_id = f"thread-{uuid.uuid4().hex[:8]}"
        st.session_state.history = []
        st.session_state.pending_interrupt = None
        st.rerun()
    st.markdown("---")
    st.markdown(
        "**Try:**\n"
        "- _How do I reset my password?_ (RAG)\n"
        "- _I was double charged, I want a refund_ (HITL)\n"
        "- _What plan am I on?_ (account)\n"
        "- _i want to see the details of my invoices and billing history_(billings)\n"
    )


# --- API calls ------------------------------------------------------------
def api_post(path: str, payload: dict) -> dict:
    try:
        resp = requests.post(f"{API_URL}{path}", json=payload, timeout=120)
        resp.raise_for_status()
        return resp.json()
    except requests.RequestException as exc:
        return {"status": "error", "error": str(exc)}


def handle_response(data: dict):
    """Update session state from an API response."""
    status = data.get("status")
    if status == "approval_required":
        st.session_state.pending_interrupt = data["interrupt"]
    elif status == "answer":
        st.session_state.history.append(("assistant", data["answer"]))
    elif status == "error":
        st.session_state.history.append(("assistant", f"⚠️ Backend error: {data['error']}"))


# --- render prior turns ---------------------------------------------------
for role, text in st.session_state.history:
    with st.chat_message(role):
        st.markdown(text)

# --- pending approval (HITL) ----------------------------------------------
if st.session_state.pending_interrupt:
    intr = st.session_state.pending_interrupt
    with st.chat_message("assistant"):
        st.warning(f"🔐 **Approval needed:** {intr.get('prompt', 'Approve this action?')}")
        col1, col2 = st.columns(2)
        approve = col1.button("✅ Approve", use_container_width=True)
        reject = col2.button("❌ Reject", use_container_width=True)

    if approve or reject:
        payload = {
            "thread_id": st.session_state.thread_id,
            "customer_id": customer_id,
            "decision": "approve" if approve else "reject",
        }
        if "amount" in intr:
            payload["amount"] = intr["amount"]
        with st.spinner("Processing…"):
            data = api_post("/resume", payload)
        st.session_state.pending_interrupt = None
        handle_response(data)
        st.rerun()

# --- chat input -----------------------------------------------------------
prompt = st.chat_input("Ask a support question…", disabled=bool(st.session_state.pending_interrupt))
if prompt:
    st.session_state.history.append(("user", prompt))
    with st.chat_message("user"):
        st.markdown(prompt)
    with st.chat_message("assistant"):
        with st.spinner("Thinking…"):
            data = api_post("/chat", {
                "thread_id": st.session_state.thread_id,
                "customer_id": customer_id,
                "message": prompt,
            })
        handle_response(data)
    st.rerun()
