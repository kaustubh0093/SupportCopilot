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

# Seed the business DB schema + demo data, then build the FAISS KB index.
# Both run at build time so the image boots ready; data/ lives on a volume,
# and init_db/ingest are idempotent (INSERT OR IGNORE / index rebuild).
RUN python -m scripts.init_db \
    && (python -m scripts.ingest_kb || echo ">> KB index will be built on first start")

EXPOSE 8000 8501

# Default: run the FastAPI backend. docker-compose overrides this for the UI service.
CMD ["uvicorn", "app.api:app", "--host", "0.0.0.0", "--port", "8000"]
