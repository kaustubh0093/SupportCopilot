"""Shared identity/role resolution, used by tools, agents, and nodes.

Kept in one place so customer/admin scoping logic can't drift between call sites.
"""
from __future__ import annotations

from langgraph.config import get_config


def cfg() -> dict:
    try:
        return get_config()["configurable"]
    except Exception:  # noqa: BLE001 - outside a graph run (e.g. unit test)
        return {}


def role() -> str:
    return cfg().get("role", "customer")


def is_admin() -> bool:
    return role() == "admin"


def requester_id() -> str:
    """The logged-in identity making the request (always the actor, never the target)."""
    return cfg().get("customer_id", "demo")


def customer_id() -> str:
    """The customer this turn's data/actions target.

    - customer role: always their own logged-in id (cannot target others).
    - admin role: the target_customer_id they're inspecting, else their own.
    """
    own = requester_id()
    if is_admin():
        return cfg().get("target_customer_id") or own
    return own
