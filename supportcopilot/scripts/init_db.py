from __future__ import annotations

import sqlite3
from pathlib import Path

DB_PATH = Path(__file__).resolve().parents[1] / "data" / "business.db"


SCHEMA = """
PRAGMA journal_mode=WAL;
PRAGMA foreign_keys=ON;

CREATE TABLE IF NOT EXISTS customers (
    id              TEXT PRIMARY KEY,
    name            TEXT NOT NULL,
    email           TEXT UNIQUE NOT NULL,
    plan            TEXT NOT NULL DEFAULT 'Free',
    monthly_charge  REAL NOT NULL DEFAULT 0.0,
    seats           INTEGER NOT NULL DEFAULT 1,
    status          TEXT NOT NULL DEFAULT 'active',   -- active | suspended | cancelled
    payment_method  TEXT,
    joined_date     TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS plans (
    name            TEXT PRIMARY KEY,
    monthly_price   REAL NOT NULL,
    max_seats       INTEGER NOT NULL,
    features        TEXT NOT NULL   -- comma-separated list
);

CREATE TABLE IF NOT EXISTS invoices (
    id              TEXT PRIMARY KEY,
    customer_id     TEXT NOT NULL REFERENCES customers(id),
    amount          REAL NOT NULL,
    status          TEXT NOT NULL DEFAULT 'paid',  -- paid | failed | overdue | refunded
    date            TEXT NOT NULL,
    description     TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS account_events (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    customer_id     TEXT NOT NULL REFERENCES customers(id),
    event_type      TEXT NOT NULL,   -- refund | plan_change | cancellation | reactivation
    detail          TEXT NOT NULL,   -- human-readable description of what changed
    old_value       TEXT,            -- previous value (plan name, amount, status)
    new_value       TEXT,            -- new value
    created_at      TEXT NOT NULL DEFAULT (datetime('now'))
);
"""

PLANS = [
    ("Free",       0.0,   1,  "5 projects,Community support"),
    ("Pro",        29.0,  5,  "Unlimited projects,Priority email support,API access"),
    ("Business",   79.0,  15, "Everything in Pro,SSO,Audit logs,Phone support"),
    ("Enterprise", 199.0, 999,"Everything in Business,Custom SLA,Dedicated CSM,On-prem option"),
]

CUSTOMERS = [
    ("cust-001", "Sumit Mahajan",   "sumit@example.com",    "Pro",        29.0,  3,  "active",    "Visa ending 4242",       "2024-01-15"),
    ("cust-002", "Alex Rivera",     "alex@example.com",     "Free",        0.0,  1,  "active",     None,                    "2024-06-01"),
    ("cust-003", "Sarah Chen",      "sarah@example.com",    "Enterprise", 199.0, 25, "active",    "Mastercard ending 5555", "2023-11-01"),
    ("cust-004", "James Okafor",    "james@example.com",    "Business",   79.0,  8,  "suspended", "Visa ending 9999",       "2024-03-20"),
    ("cust-005", "Priya Sharma",    "priya@example.com",    "Pro",         29.0, 2,  "active",    "Amex ending 0001",       "2025-02-10"),
    ("demo",     "Demo User",       "demo@example.com",     "Pro",         29.0, 3,  "active",    "Visa ending 1234",       "2025-01-01"),
]

INVOICES = [
    # cust-001
    ("INV-1005", "cust-001", 29.0,  "paid",    "2025-01-01", "Pro plan - Jan 2025"),
    ("INV-1006", "cust-001", 29.0,  "paid",    "2025-02-01", "Pro plan - Feb 2025"),
    ("INV-1007", "cust-001", 29.0,  "paid",    "2025-03-01", "Pro plan - Mar 2025"),
    ("INV-1008", "cust-001", 29.0,  "paid",    "2025-04-01", "Pro plan - Apr 2025"),
    ("INV-1009", "cust-001", 58.0,  "paid",    "2025-04-15", "Seat upgrade (2→4 seats, prorated)"),
    ("INV-1010", "cust-001", 29.0,  "paid",    "2025-05-01", "Pro plan - May 2025"),
    ("INV-1011", "cust-001", 29.0,  "overdue", "2025-06-01", "Pro plan - Jun 2025"),
    # cust-002
    ("INV-3001", "cust-002",  0.0,  "paid",    "2025-06-01", "Free plan - no charge"),
    # cust-003
    ("INV-4001", "cust-003", 199.0, "paid",    "2025-04-01", "Enterprise plan - Apr 2025"),
    ("INV-4002", "cust-003", 199.0, "paid",    "2025-05-01", "Enterprise plan - May 2025"),
    ("INV-4003", "cust-003", 199.0, "paid",    "2025-06-01", "Enterprise plan - Jun 2025"),
    # cust-004
    ("INV-5001", "cust-004", 79.0,  "paid",    "2025-04-01", "Business plan - Apr 2025"),
    ("INV-5002", "cust-004", 79.0,  "failed",  "2025-05-01", "Business plan - May 2025 (card declined)"),
    ("INV-5003", "cust-004", 79.0,  "failed",  "2025-06-01", "Business plan - Jun 2025 (account suspended)"),
    # cust-005
    ("INV-6001", "cust-005", 29.0,  "paid",    "2025-04-01", "Pro plan - Apr 2025"),
    ("INV-6002", "cust-005", 29.0,  "paid",    "2025-05-01", "Pro plan - May 2025"),
    ("INV-6003", "cust-005", 29.0,  "paid",    "2025-06-01", "Pro plan - Jun 2025"),
    # demo
    ("INV-2001", "demo",     29.0,  "paid",    "2025-03-01", "Pro plan - Mar 2025"),
    ("INV-2002", "demo",     29.0,  "paid",    "2025-04-01", "Pro plan - Apr 2025"),
    ("INV-2003", "demo",     87.0,  "paid",    "2025-04-10", "Annual top-up (3 months prepaid)"),
    ("INV-2004", "demo",     29.0,  "paid",    "2025-05-01", "Pro plan - May 2025"),
    ("INV-2005", "demo",     29.0,  "failed",  "2025-06-01", "Pro plan - Jun 2025 (payment failed)"),
]


def init(db_path: Path = DB_PATH) -> None:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path))
    conn.executescript(SCHEMA)

    conn.executemany(
        "INSERT OR IGNORE INTO plans VALUES (?,?,?,?)", PLANS
    )
    conn.executemany(
        "INSERT OR IGNORE INTO customers VALUES (?,?,?,?,?,?,?,?,?)", CUSTOMERS
    )
    conn.executemany(
        "INSERT OR IGNORE INTO invoices VALUES (?,?,?,?,?,?)", INVOICES
    )
    conn.commit()
    conn.close()
    print(f"Database initialised at {db_path}")
    print(f"  {len(CUSTOMERS)} customers, {len(INVOICES)} invoices, {len(PLANS)} plans")


if __name__ == "__main__":
    init()
