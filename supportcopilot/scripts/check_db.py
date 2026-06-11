"""Quick DB inspector — run anytime to see current Postgres state."""
import sys
sys.path.insert(0, ".")

import psycopg
from psycopg.rows import dict_row

from app.config import settings

with psycopg.connect(settings.pg_dsn, row_factory=dict_row) as conn:
    print("\n=== ROW COUNTS ===")
    for t in ("plans", "customers", "invoices", "account_events"):
        print(f"  {conn.execute(f'SELECT count(*) c FROM {t}').fetchone()['c']:>6} {t}")

    print("\n=== CUSTOMERS BY STATUS ===")
    for r in conn.execute("SELECT status, count(*) c FROM customers GROUP BY status ORDER BY c DESC"):
        print(f"  {r['status']:<12} {r['c']}")

    print("\n=== SAMPLE CUSTOMERS ===")
    for r in conn.execute("SELECT id, name, plan, status, monthly_charge FROM customers ORDER BY id LIMIT 8"):
        print("  ", dict(r))

    print("\n=== INVOICES BY STATUS ===")
    for r in conn.execute("SELECT status, count(*) c FROM invoices GROUP BY status ORDER BY c DESC"):
        print(f"  {r['status']:<10} {r['c']}")

    print("\n=== RECENT ACCOUNT EVENTS ===")
    rows = conn.execute(
        "SELECT id, customer_id, event_type, detail, created_at "
        "FROM account_events ORDER BY id DESC LIMIT 20"
    ).fetchall()
    if rows:
        for r in rows:
            print("  ", dict(r))
    else:
        print("  (no events yet)")
