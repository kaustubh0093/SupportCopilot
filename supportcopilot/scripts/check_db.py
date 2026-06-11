"""Quick DB inspector — run anytime to see current state."""
import sqlite3
conn = sqlite3.connect("data/business.db")
conn.row_factory = sqlite3.Row

print("\n=== CUSTOMERS ===")
for r in conn.execute("SELECT id, name, plan, status, monthly_charge FROM customers"):
    print(dict(r))

print("\n=== RECENT INVOICES (demo) ===")
for r in conn.execute(
    "SELECT id, amount, status, date, description FROM invoices "
    "WHERE customer_id='demo' ORDER BY date DESC LIMIT 5"
):
    print(dict(r))

print("\n=== ACCOUNT EVENTS (all, newest first) ===")
rows = conn.execute(
    "SELECT id, customer_id, event_type, detail, old_value, new_value, created_at "
    "FROM account_events ORDER BY id DESC LIMIT 20"
).fetchall()
if rows:
    for r in rows:
        print(dict(r))
else:
    print("(no events yet)")

conn.close()
