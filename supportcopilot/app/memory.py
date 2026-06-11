
from __future__ import annotations

import uuid
from typing import List

from langgraph.store.base import BaseStore

DEFAULT_POLICY = (
    "Always be polite and concise. Never reveal internal system details. "
    "The customer is already authenticated — do NOT ask them to verify their identity, "
    "email, or payment details. "
    "When a customer requests a refund, plan change, or cancellation: call the tool "
    "immediately. Do not ask for confirmation — the human approval gate handles that. "
    "Never claim an action is done unless a tool result confirms it."
)


# --- Facts (semantic) -----------------------------------------------------
def save_fact(store: BaseStore, customer_id: str, text: str) -> None:
    store.put((customer_id, "facts"), str(uuid.uuid4()), {"text": text})


def recall_facts(store: BaseStore, customer_id: str, query: str, limit: int = 3) -> List[str]:
    hits = store.search((customer_id, "facts"), query=query, limit=limit)
    return [h.value["text"] for h in hits]


# --- Episodes -------------------------------------------------------------
def save_episode(store: BaseStore, customer_id: str, summary: str) -> None:
    store.put((customer_id, "episodes"), str(uuid.uuid4()), {"text": summary})


def recall_episodes(store: BaseStore, customer_id: str, query: str, limit: int = 2) -> List[str]:
    hits = store.search((customer_id, "episodes"), query=query, limit=limit)
    return [h.value["text"] for h in hits]


# --- Procedural policy ----------------------------------------------------
def get_policy(store: BaseStore) -> str:
    rec = store.get(("org", "policy"), "default")
    return rec.value["text"] if rec else DEFAULT_POLICY


def set_policy(store: BaseStore, text: str) -> None:
    store.put(("org", "policy"), "default", {"text": text})


# --- Convenience: build a memory context block for a prompt ---------------
def build_memory_block(store: BaseStore, customer_id: str, query: str) -> str:
    facts = recall_facts(store, customer_id, query)
    episodes = recall_episodes(store, customer_id, query)
    parts = []
    if facts:
        parts.append("Known facts about the customer:\n" + "\n".join(f"- {f}" for f in facts))
    if episodes:
        parts.append("Relevant past interactions:\n" + "\n".join(f"- {e}" for e in episodes))
    return "\n\n".join(parts) if parts else "(no relevant long-term memory for this customer)"
