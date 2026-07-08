
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

# Load .env if present (no-op in Docker where env is injected directly).
load_dotenv()


_ROOT = Path(__file__).resolve().parents[1]


@dataclass(frozen=True)
class Settings:
    # --- LLM ---
    groq_api_key: str = os.environ.get("GROQ_API_KEY", "")
    model_strong: str = os.environ.get("LLM_MODEL_STRONG", "openai/gpt-oss-120b")
    model_fast: str = os.environ.get("LLM_MODEL_FAST", "openai/gpt-oss-20b")

    # --- Embeddings ---
    embed_model: str = os.environ.get("EMBED_MODEL", "sentence-transformers/all-MiniLM-L6-v2")
    embed_dims: int = int(os.environ.get("EMBED_DIMS", "384"))

    # --- Storage layout ---
    data_dir: str = os.environ.get("DATA_DIR", str(_ROOT / "data"))
    # "sqlite" (durable, default) | "memory" (ephemeral, for tests)
    persistence_backend: str = os.environ.get("PERSISTENCE_BACKEND", "sqlite")

    # --- Business database (Postgres) ---
    # Connection string for the business data (customers/invoices/plans).
    database_url: str = os.environ.get("DATABASE_URL", "")

    # --- KB vector index (FAISS on disk) ---
    faiss_index_path: str = os.environ.get(
        "FAISS_INDEX_PATH", str(_ROOT / "data" / "faiss_index")
    )

    # --- Optional services ---
    tavily_api_key: str = os.environ.get("TAVILY_API_KEY", "")

    # --- Guardrails ---
    guardrails_enabled: bool = os.environ.get("GUARDRAILS_ENABLED", "true").lower() == "true"

    # --- Behaviour tunables ---
    retrieval_k: int = int(os.environ.get("RETRIEVAL_K", "4"))
    max_rag_retries: int = int(os.environ.get("MAX_RAG_RETRIES", "2"))
    max_agent_steps: int = int(os.environ.get("MAX_AGENT_STEPS", "6"))       # ReAct loop cap
    summary_trigger_messages: int = int(os.environ.get("SUMMARY_TRIGGER_MESSAGES", "12"))
    summary_keep_recent: int = int(os.environ.get("SUMMARY_KEEP_RECENT", "4"))
    recursion_limit: int = int(os.environ.get("RECURSION_LIMIT", "25"))
    max_routes: int = int(os.environ.get("MAX_ROUTES", "2"))                   # triage re-route cap
    policy_review_interval: int = int(os.environ.get("POLICY_REVIEW_INTERVAL", "10"))  # AI turns between policy proposals

    # --- Business rules ---
    refund_min_invoice: float = float(os.environ.get("REFUND_MIN_INVOICE", "50.0"))

    @property
    def pg_dsn(self) -> str:
        """DATABASE_URL with any SQLAlchemy '+driver' suffix stripped for libpq."""
        dsn = self.database_url
        scheme, sep, rest = dsn.partition("://")
        if sep and "+" in scheme:
            scheme = scheme.split("+", 1)[0]
            dsn = f"{scheme}://{rest}"
        return dsn

    @property
    def web_search_enabled(self) -> bool:
        return bool(self.tavily_api_key)

    @property
    def langsmith_enabled(self) -> bool:
        return os.environ.get("LANGSMITH_TRACING", "false").lower() == "true"

    def require_groq(self) -> None:
        if not self.groq_api_key:
            raise RuntimeError(
                "GROQ_API_KEY is not set. Copy .env.example to .env and add your key."
            )


settings = Settings()
