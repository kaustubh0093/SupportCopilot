from __future__ import annotations

import logging
import sqlite3
from functools import lru_cache
from pathlib import Path
from typing import Tuple

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.store.base import BaseStore

from app.config import settings
from app.embeddings import get_embeddings

log = logging.getLogger(__name__)

# Keep references so the connections aren't garbage-collected (which would close
# them) while the process is alive.
_connections: list[sqlite3.Connection] = []


def _open(path: Path, *, autocommit: bool) -> sqlite3.Connection:
    """Open a long-lived SQLite connection tuned for a server process."""
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(
        str(path),
        check_same_thread=False,                 # uvicorn uses a thread pool
        isolation_level=None if autocommit else "",
    )
    # WAL = better read/write concurrency; NORMAL sync = durable enough + fast.
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA synchronous=NORMAL")
    conn.execute("PRAGMA busy_timeout=5000")     # wait, don't fail, on lock
    _connections.append(conn)
    return conn


def _build_sqlite() -> Tuple[BaseCheckpointSaver, BaseStore]:
    from langgraph.checkpoint.sqlite import SqliteSaver
    from langgraph.store.sqlite import SqliteStore

    data_dir = Path(settings.data_dir)

    # Short-term: conversation checkpoints. Default isolation (SqliteSaver
    # manages commits via its own context-managed cursor).
    cp_conn = _open(data_dir / "checkpoints.db", autocommit=False)
    checkpointer = SqliteSaver(cp_conn)
    checkpointer.setup()

    # Long-term: semantic store. Needs autocommit so it can BEGIN its own txns.
    store_conn = _open(data_dir / "store.db", autocommit=True)
    store = SqliteStore(
        store_conn,
        index={"embed": get_embeddings(), "dims": settings.embed_dims},
    )
    store.setup()

    log.info("Persistence: durable SQLite at %s (survives restarts).", data_dir)
    return checkpointer, store


def _build_memory() -> Tuple[BaseCheckpointSaver, BaseStore]:
    from langgraph.checkpoint.memory import InMemorySaver
    from langgraph.store.memory import InMemoryStore

    store = InMemoryStore(index={"embed": get_embeddings(), "dims": settings.embed_dims})
    log.warning("Persistence: IN-MEMORY fallback (NOT durable across restarts).")
    return InMemorySaver(), store


@lru_cache(maxsize=1)
def get_persistence() -> Tuple[BaseCheckpointSaver, BaseStore]:
    """Return (checkpointer, store), cached for the process.

    Durable SQLite by default; in-memory only if SQLite setup fails or is
    explicitly disabled via ``PERSISTENCE_BACKEND=memory``.
    """
    if settings.persistence_backend == "memory":
        return _build_memory()
    try:
        return _build_sqlite()
    except Exception as exc:  # noqa: BLE001
        log.error("SQLite persistence failed (%s); falling back to in-memory.", exc)
        return _build_memory()


def close_persistence() -> None:
    """Close open connections and clear the cache (for tests / clean shutdown)."""
    for conn in _connections:
        try:
            conn.close()
        except Exception:  # noqa: BLE001
            pass
    _connections.clear()
    get_persistence.cache_clear()
