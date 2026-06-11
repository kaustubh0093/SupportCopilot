"""DB watcher — polls business.db every N seconds and prints new account_events.

Usage:
    python scripts/db_watcher.py           # default: check every 10 seconds
    python scripts/db_watcher.py --interval 30
    python scripts/db_watcher.py --once    # single snapshot, then exit

It remembers the last event ID it saw in a small state file so restarts don't
re-print old rows. Delete scripts/.watcher_state to reset.
"""
from __future__ import annotations

import argparse
import json
import sqlite3
import time
from datetime import datetime
from pathlib import Path

DB_PATH = Path(__file__).parent.parent / "data" / "business.db"
STATE_PATH = Path(__file__).parent / ".watcher_state"
DEFAULT_INTERVAL = 10  # seconds


def _load_state() -> dict:
    if STATE_PATH.exists():
        try:
            return json.loads(STATE_PATH.read_text())
        except Exception:
            pass
    return {"last_event_id": 0, "last_customer_snapshot": {}}


def _save_state(state: dict) -> None:
    STATE_PATH.write_text(json.dumps(state))


def _snapshot(conn: sqlite3.Connection) -> dict:
    """Return current customer plan/status keyed by id."""
    rows = conn.execute("SELECT id, plan, status, monthly_charge FROM customers").fetchall()
    return {r["id"]: dict(r) for r in rows}


def _check(state: dict, verbose: bool = False) -> dict:
    if not DB_PATH.exists():
        print(f"[watcher] DB not found at {DB_PATH}")
        return state

    conn = sqlite3.connect(str(DB_PATH))
    conn.row_factory = sqlite3.Row

    # --- new account_events ---
    new_events = conn.execute(
        "SELECT id, customer_id, event_type, detail, created_at "
        "FROM account_events WHERE id > ? ORDER BY id",
        (state["last_event_id"],),
    ).fetchall()

    if new_events:
        print(f"\n[{datetime.now().strftime('%H:%M:%S')}] {len(new_events)} new event(s):")
        for e in new_events:
            print(f"  [{e['event_type'].upper()}] cust={e['customer_id']} — {e['detail']}  (at {e['created_at']})")
        state["last_event_id"] = new_events[-1]["id"]
    elif verbose:
        print(f"[{datetime.now().strftime('%H:%M:%S')}] No new events (last id={state['last_event_id']})")

    # --- detect customer plan/status drift ---
    current = _snapshot(conn)
    prev = state.get("last_customer_snapshot", {})
    for cid, row in current.items():
        old = prev.get(cid)
        if old is None:
            print(f"  [NEW CUSTOMER] {cid}: plan={row['plan']} status={row['status']}")
        else:
            for field in ("plan", "status", "monthly_charge"):
                if old[field] != row[field]:
                    print(f"  [DRIFT] {cid}.{field}: {old[field]} → {row[field]}")
    state["last_customer_snapshot"] = current

    conn.close()
    return state


def main() -> None:
    parser = argparse.ArgumentParser(description="Poll business.db for changes")
    parser.add_argument("--interval", type=int, default=DEFAULT_INTERVAL,
                        help="Seconds between checks (default: 10)")
    parser.add_argument("--once", action="store_true",
                        help="Run one check then exit (good for cron)")
    parser.add_argument("--verbose", action="store_true",
                        help="Print a heartbeat even when nothing changed")
    parser.add_argument("--reset", action="store_true",
                        help="Clear saved state and print everything from scratch")
    args = parser.parse_args()

    if args.reset and STATE_PATH.exists():
        STATE_PATH.unlink()
        print("[watcher] State reset.")

    state = _load_state()

    if args.once:
        state = _check(state, verbose=True)
        _save_state(state)
        return

    print(f"[watcher] Watching {DB_PATH} every {args.interval}s. Ctrl+C to stop.")
    try:
        while True:
            state = _check(state, verbose=args.verbose)
            _save_state(state)
            time.sleep(args.interval)
    except KeyboardInterrupt:
        print("\n[watcher] Stopped.")
        _save_state(state)


if __name__ == "__main__":
    main()
