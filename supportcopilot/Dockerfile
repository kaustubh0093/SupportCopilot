FROM python:3.12-slim AS base

# System deps: build tools for faiss/sentence-transformers wheels + curl for healthchecks.
RUN apt-get update \
    && apt-get install -y --no-install-recommends build-essential curl \
    && rm -rf /var/lib/apt/lists/*

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    HF_HOME=/app/.cache/huggingface

WORKDIR /app

# Install dependencies first for better layer caching.
COPY requirements.txt .
RUN pip install --upgrade pip && pip install -r requirements.txt

# Application code.
COPY . .

# Pre-download the embedding model into the image so the first request is fast
# and the container does not need network access at runtime for embeddings.
RUN python -c "from sentence_transformers import SentenceTransformer; \
import os; SentenceTransformer(os.environ.get('EMBED_MODEL', 'sentence-transformers/all-MiniLM-L6-v2'))"

# Non-root user.
RUN useradd --create-home --uid 10001 appuser \
    && mkdir -p /app/data /app/.cache \
    && chown -R appuser:appuser /app
USER appuser

# Build the FAISS KB index at build time so the image boots ready.
# The business DB now lives in PostgreSQL (no server at build time), so the
# schema + seed run at container startup instead — see docker-compose `command`,
# which calls `python scripts/init_db.py` once Postgres is healthy.
RUN python -m scripts.ingest_kb || echo ">> KB index will be built on first start"

EXPOSE 8000 8501

# Default: run the FastAPI backend. docker-compose overrides this for the UI service.
CMD ["uvicorn", "app.api:app", "--host", "0.0.0.0", "--port", "8000"]
