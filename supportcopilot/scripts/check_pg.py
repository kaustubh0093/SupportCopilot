"""Check which database is configured and whether Postgres is reachable.

Reads the connection string from the environment (DATABASE_URL by default,
falling back to a few common names), then:
  1. Reports whether you're pointed at Postgres or SQLite.
  2. If Postgres: opens a real connection and prints server version, current
     database/user, host:port, and whether it's running locally.

Usage:
    python scripts/check_pg.py
    python scripts/check_pg.py "postgresql://user:pass@localhost:5432/mydb"
"""
from __future__ import annotations

import os
import sys
from urllib.parse import urlsplit

from dotenv import load_dotenv

load_dotenv()

# Env var names we'll look for, in priority order.
_ENV_KEYS = ("DATABASE_URL", "POSTGRES_URL", "PG_CONNECTION_STRING", "DB_URL")
_LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1", "", None}


def _resolve_dsn() -> tuple[str, str]:
    """Return (dsn, source) from CLI arg or environment."""
    if len(sys.argv) > 1 and sys.argv[1].strip():
        return sys.argv[1].strip(), "command-line argument"
    for key in _ENV_KEYS:
        val = os.environ.get(key, "").strip()
        if val:
            return val, f"${key}"
    return "", ""


def _redact(dsn: str) -> str:
    """Hide the password when echoing the DSN."""
    parts = urlsplit(dsn)
    if parts.password:
        netloc = parts.netloc.replace(f":{parts.password}@", ":****@")
        return dsn.replace(parts.netloc, netloc)
    return dsn


def _is_postgres(dsn: str) -> bool:
    return dsn.split("://", 1)[0].lower() in {
        "postgres", "postgresql", "postgresql+psycopg", "postgresql+psycopg2",
    }


def _normalize(dsn: str) -> str:
    """Strip SQLAlchemy-style driver suffix so libpq accepts the DSN."""
    scheme, _, rest = dsn.partition("://")
    if "+" in scheme:
        scheme = scheme.split("+", 1)[0]
    return f"{scheme}://{rest}"


def main() -> int:
    dsn, source = _resolve_dsn()

    if not dsn:
        print("No connection string found.")
        print(f"  Set one of {', '.join(_ENV_KEYS)} in your .env, or pass it as an argument.")
        print("  Falling back to SQLite (DATA_DIR/*.db) — Postgres NOT configured.")
        return 1

    print(f"Connection string source : {source}")
    print(f"Connection string        : {_redact(dsn)}")

    if not _is_postgres(dsn):
        scheme = dsn.split('://', 1)[0]
        print(f"\nDetected DB type         : {scheme} (NOT Postgres)")
        if scheme.lower().startswith("sqlite"):
            print("You're still on SQLite. Point DATABASE_URL at Postgres to switch.")
        return 0

    print("Detected DB type         : PostgreSQL")

    parts = urlsplit(_normalize(dsn))
    host, port = parts.hostname, parts.port or 5432
    local = "yes (local)" if host in _LOCAL_HOSTS else f"no (remote: {host})"
    print(f"Target host:port         : {host or 'localhost'}:{port}  ->  {local}")

    try:
        import psycopg
    except ImportError:
        print("\npsycopg not installed. Run:  pip install 'psycopg[binary]'")
        return 2

    print("\nAttempting connection ...")
    try:
        with psycopg.connect(_normalize(dsn), connect_timeout=5) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT version(), current_database(), current_user, "
                    "inet_server_addr(), inet_server_port()"
                )
                version, db, user, srv_addr, srv_port = cur.fetchone()
        print("CONNECTED — Postgres is running and reachable.\n")
        print(f"  Server version  : {version.split(',')[0]}")
        print(f"  Database        : {db}")
        print(f"  User            : {user}")
        print(f"  Server address  : {srv_addr or 'local socket'}:{srv_port}")
        return 0
    except psycopg.OperationalError as e:
        print("FAILED to connect — Postgres is NOT reachable.\n")
        print(f"  Error: {str(e).strip()}")
        print("\n  Likely causes: server not started, wrong host/port, "
              "bad credentials, or firewall.")
        return 3


if __name__ == "__main__":
    raise SystemExit(main())
