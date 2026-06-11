"""Initialise the Postgres business database with a large, anonymized dataset.

Simple 4-table schema (plans, customers, invoices, account_events) seeded with
hundreds of synthetic customers and thousands of invoices so the agent can be
exercised at scale. All names are fictional and generated.

Usage:
    python scripts/init_db.py            # create schema + seed (idempotent)
    python scripts/init_db.py --reset    # drop & recreate everything
"""
from __future__ import annotations

import random
import sys

# Allow running as `python scripts/init_db.py` from the project root.
sys.path.insert(0, ".")

import psycopg
from psycopg.rows import dict_row

from app.config import settings

# Deterministic generation so re-runs produce the same dataset.
RNG = random.Random(42)

N_CUSTOMERS = 600

SCHEMA = """
CREATE TABLE IF NOT EXISTS plans (
    name            TEXT PRIMARY KEY,
    monthly_price   NUMERIC(10,2) NOT NULL,
    max_seats       INTEGER NOT NULL,
    features        TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS customers (
    id              TEXT PRIMARY KEY,
    name            TEXT NOT NULL,
    email           TEXT UNIQUE NOT NULL,
    plan            TEXT NOT NULL DEFAULT 'Free',   -- may be 'Cancelled' (not a plans row)
    monthly_charge  NUMERIC(10,2) NOT NULL DEFAULT 0.0,
    seats           INTEGER NOT NULL DEFAULT 1,
    status          TEXT NOT NULL DEFAULT 'active',   -- active | suspended | cancelled
    payment_method  TEXT,
    joined_date     DATE NOT NULL
);

CREATE TABLE IF NOT EXISTS invoices (
    id              TEXT PRIMARY KEY,
    customer_id     TEXT NOT NULL REFERENCES customers(id),
    amount          NUMERIC(10,2) NOT NULL,
    status          TEXT NOT NULL DEFAULT 'paid',     -- paid | failed | overdue | refunded
    date            DATE NOT NULL,
    description     TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS account_events (
    id              BIGSERIAL PRIMARY KEY,
    customer_id     TEXT NOT NULL REFERENCES customers(id),
    event_type      TEXT NOT NULL,
    detail          TEXT NOT NULL,
    old_value       TEXT,
    new_value       TEXT,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS pending_approvals (
    id              BIGSERIAL PRIMARY KEY,
    customer_id     TEXT NOT NULL,
    action          TEXT NOT NULL,
    args            JSONB NOT NULL DEFAULT '{}',
    requested_by    TEXT NOT NULL,
    status          TEXT NOT NULL DEFAULT 'pending',
    result          TEXT,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    resolved_at     TIMESTAMPTZ
);

CREATE INDEX IF NOT EXISTS idx_invoices_customer ON invoices(customer_id);
CREATE INDEX IF NOT EXISTS idx_events_customer ON account_events(customer_id);
CREATE INDEX IF NOT EXISTS idx_approvals_status ON pending_approvals(status);
"""

DROP = """
DROP TABLE IF EXISTS pending_approvals CASCADE;
DROP TABLE IF EXISTS account_events CASCADE;
DROP TABLE IF EXISTS invoices CASCADE;
DROP TABLE IF EXISTS customers CASCADE;
DROP TABLE IF EXISTS plans CASCADE;
"""

PLANS = [
    ("Free",       0.0,   1,   "5 projects,Community support"),
    ("Pro",        29.0,  5,   "Unlimited projects,Priority email support,API access"),
    ("Business",   79.0,  15,  "Everything in Pro,SSO,Audit logs,Phone support"),
    ("Enterprise", 199.0, 999, "Everything in Business,Custom SLA,Dedicated CSM,On-prem option"),
]
PLAN_PRICE = {p[0]: p[1] for p in PLANS}

# --- Synthetic name pools (fictional) ---
FIRST_NAMES = [
    "Olivia", "Liam", "Emma", "Noah", "Ava", "Ethan", "Sophia", "Mason", "Isabella",
    "Lucas", "Mia", "Logan", "Amelia", "Jackson", "Harper", "Aiden", "Evelyn", "Elijah",
    "Abigail", "Daniel", "Emily", "Carter", "Ella", "Sebastian", "Grace", "Henry", "Chloe",
    "Owen", "Lily", "Wyatt", "Aria", "Leo", "Zoe", "Julian", "Nora", "Gabriel", "Hazel",
    "Mateo", "Layla", "Anthony", "Riley", "Diego", "Aurora", "Naomi", "Theo", "Maya",
    "Caleb", "Stella", "Adrian", "Ivy", "Felix", "Ruby", "Omar", "Nina", "Victor", "Clara",
]
LAST_NAMES = [
    "Smith", "Johnson", "Williams", "Brown", "Jones", "Garcia", "Miller", "Davis",
    "Rodriguez", "Martinez", "Hernandez", "Lopez", "Gonzalez", "Wilson", "Anderson",
    "Thomas", "Taylor", "Moore", "Jackson", "Martin", "Lee", "Perez", "Thompson", "White",
    "Harris", "Sanchez", "Clark", "Ramirez", "Lewis", "Robinson", "Walker", "Young", "Allen",
    "King", "Wright", "Scott", "Torres", "Nguyen", "Hill", "Flores", "Green", "Adams",
    "Nelson", "Baker", "Hall", "Rivera", "Campbell", "Mitchell", "Carter", "Roberts",
]
STATUSES = ["active", "active", "active", "active", "suspended", "cancelled"]  # weighted
CARDS = ["Visa", "Mastercard", "Amex", "Discover"]


def _payment_method() -> str | None:
    return f"{RNG.choice(CARDS)} ending {RNG.randint(1000, 9999)}"


def _gen_customers() -> list[tuple]:
    rows = []
    used_emails = set()
    for i in range(1, N_CUSTOMERS + 1):
        first, last = RNG.choice(FIRST_NAMES), RNG.choice(LAST_NAMES)
        # Plan distribution skewed toward Free/Pro like a real SaaS funnel.
        plan = RNG.choices(
            ["Free", "Pro", "Business", "Enterprise"], weights=[45, 35, 15, 5]
        )[0]
        status = RNG.choice(STATUSES)
        if status == "cancelled":
            charge, plan_name = 0.0, "Cancelled"
        else:
            plan_name = plan
            charge = PLAN_PRICE[plan]
        seats = 1 if plan == "Free" else RNG.randint(1, min(20, [1, 5, 15, 999][["Free", "Pro", "Business", "Enterprise"].index(plan)]))
        email = f"{first.lower()}.{last.lower()}{i}@example.com"
        if email in used_emails:
            email = f"{first.lower()}.{last.lower()}{i}.{RNG.randint(1,99)}@example.com"
        used_emails.add(email)
        month = RNG.randint(1, 12)
        year = RNG.choice([2023, 2024, 2024, 2025, 2025])
        joined = f"{year}-{month:02d}-{RNG.randint(1, 28):02d}"
        pm = None if plan == "Free" else _payment_method()
        rows.append((f"cust-{i:04d}", f"{first} {last}", email, plan_name,
                     charge, seats, status, pm, joined))
    return rows


def _gen_invoices(customers: list[tuple]) -> list[tuple]:
    rows = []
    inv_no = 1000
    months = [f"2025-{m:02d}-01" for m in range(1, 7)]
    month_label = ["Jan", "Feb", "Mar", "Apr", "May", "Jun"]
    for cust in customers:
        cid, _, _, plan, charge, _, status, _, _ = cust
        charge = float(charge)
        if charge == 0:
            continue  # Free / cancelled customers have no billed invoices
        for idx, date in enumerate(months):
            inv_no += 1
            # Sprinkle in failed/overdue/refunded invoices.
            roll = RNG.random()
            if status == "suspended" and idx >= 4:
                inv_status = "failed"
            elif roll < 0.04:
                inv_status = "refunded"
            elif roll < 0.10:
                inv_status = "failed"
            elif roll < 0.15:
                inv_status = "overdue"
            else:
                inv_status = "paid"
            rows.append((f"INV-{inv_no}", cid, charge, inv_status, date,
                         f"{plan} plan - {month_label[idx]} 2025"))
    return rows


def init(reset: bool = False) -> None:
    if not settings.pg_dsn:
        raise SystemExit("DATABASE_URL is not set. Add it to your .env first.")

    with psycopg.connect(settings.pg_dsn, autocommit=True, row_factory=dict_row) as conn:
        if reset:
            conn.execute(DROP)
            print("Dropped existing tables.")
        conn.execute(SCHEMA)

        with conn.cursor() as cur:
            cur.executemany(
                "INSERT INTO plans VALUES (%s,%s,%s,%s) ON CONFLICT (name) DO NOTHING",
                PLANS,
            )
            customers = _gen_customers()
            cur.executemany(
                "INSERT INTO customers VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s) "
                "ON CONFLICT (id) DO NOTHING",
                customers,
            )
            invoices = _gen_invoices(customers)
            cur.executemany(
                "INSERT INTO invoices VALUES (%s,%s,%s,%s,%s,%s) "
                "ON CONFLICT (id) DO NOTHING",
                invoices,
            )

        counts = {
            t: conn.execute(f"SELECT count(*) AS c FROM {t}").fetchone()["c"]
            for t in ("plans", "customers", "invoices", "account_events")
        }

    print(f"Database initialised at {settings.pg_dsn.rsplit('@', 1)[-1]}")
    for t, c in counts.items():
        print(f"  {c:>6} {t}")


if __name__ == "__main__":
    init(reset="--reset" in sys.argv)
