# 🛟 SupportCopilot

A customer-support copilot built with **LangGraph**, demonstrating the full curriculum: RAG, agentic RAG, multi-agent routing, human-in-the-loop, and short- + long-term memory. **FastAPI backend + Streamlit frontend**, **no database / no Docker** — runs with plain Python.

> Capstone project for the LangGraph revision notebooks (see `../notebooks/` and `../ROADMAP.md`). Every concept lands somewhere in this codebase.

---

## What it does

- 💬 Multi-turn chat that **remembers within a conversation** (in-memory checkpointer).
- 📚 Answers from a **knowledge base** via RAG over an **in-memory FAISS index** (hybrid BM25 + vector).
- 🔁 **Agentic RAG**: grades retrieved docs, rewrites the query, and **falls back to web search** when the KB can't help.
- 🧭 **Triage supervisor** routes each message to a specialist: billing / technical (RAG) / account / general.
- 🔐 **Human-in-the-loop**: refunds and cancellations **pause for approval** before executing.
- 🧠 **Long-term memory**: remembers each customer **across sessions** with **semantic recall** (in-memory store).
- ✂️ Long threads are **summarized** to stay within the context window.

> **Note:** memory (chat history + long-term store) is **in-memory only** and resets when the backend restarts. The FAISS KB index is saved to disk (`data/faiss_index`). To make memory durable later, swap the persistence layer for SQLite/Postgres (notebook 16) — no other code changes.

## Architecture

```
                       ┌──────────────┐      HTTP       ┌────────────────────┐
   Browser  ──────────▶│  Streamlit   │ ───────────────▶│   FastAPI (app/api)│
                       │  (ui_streamlit)               │   /chat  /resume    │
                       └──────────────┘ ◀───────────────└─────────┬──────────┘
                                                                   │ invoke / resume
                                                                   ▼
   START → recall_memory → triage ─┬→ billing_agent ──┐   (HITL refund approval)
                                   ├→ account_agent ──┤   (HITL cancel approval)
                                   ├→ rag (subgraph) ─┤   (agentic RAG + web fallback)
                                   └→ general ────────┘   (memory-aware chat)
                                            ↓
                                        finalize → summarize? → END
```

| Layer | File(s) |
|---|---|
| FastAPI backend | `app/api.py` |
| Streamlit frontend (calls the API) | `app/ui_streamlit.py` |
| Config / env | `app/config.py` |
| LLM (Groq, 2 tiers) | `app/llm.py` |
| Embeddings (local HF) | `app/embeddings.py` |
| Persistence (in-memory checkpointer + store) | `app/persistence.py` |
| Graph state | `app/state.py` |
| Long-term memory helpers | `app/memory.py` |
| KB retrieval (FAISS hybrid) | `app/retrieval.py` |
| Triage / supervisor | `app/nodes/triage.py` |
| Agentic RAG subgraph | `app/nodes/rag.py` |
| Billing / account agents (+ HITL) | `app/nodes/billing_agent.py`, `account_agent.py` |
| Memory-aware chat + finalize | `app/nodes/common.py` |
| Summarization | `app/nodes/summarize.py` |
| Graph assembly | `app/graph.py` |
| KB ingestion | `scripts/ingest_kb.py` |

---

## Quick start

```bash
cd supportcopilot
python -m venv .venv
# Windows:
.venv\Scripts\activate
# macOS/Linux:
# source .venv/bin/activate

pip install -r requirements.txt

cp .env.example .env          # then set GROQ_API_KEY=...   (Windows: copy .env.example .env)
```

Get a free Groq API key at <https://console.groq.com>.

### Easiest: one command runs both backend + UI

```bash
python run.py
```

This builds the KB index (first run), starts FastAPI on `:8000`, and Streamlit on `:8501`. Open <http://localhost:8501>.

### Or run the two pieces yourself (two terminals)

```bash
# 1) build the KB index once
python -m scripts.ingest_kb

# 2) backend
uvicorn app.api:app --port 8000        # API docs at http://localhost:8000/docs

# 3) frontend (new terminal, same venv)
streamlit run app/ui_streamlit.py      # UI at http://localhost:8501
```

---

## Using the API directly (no UI)

```bash
# Ask a question
curl -X POST http://localhost:8000/chat \
  -H "Content-Type: application/json" \
  -d '{"thread_id":"t1","customer_id":"demo","message":"How do I reset my password?"}'

# A refund request returns status "approval_required"; approve it:
curl -X POST http://localhost:8000/chat \
  -H "Content-Type: application/json" \
  -d '{"thread_id":"t2","customer_id":"demo","message":"I want a refund"}'
curl -X POST http://localhost:8000/resume \
  -H "Content-Type: application/json" \
  -d '{"thread_id":"t2","customer_id":"demo","decision":"approve","amount":8.0}'
```

Interactive API docs (Swagger) are at <http://localhost:8000/docs>.

---

## Things to try in the UI

| Message | Exercises |
|---|---|
| *How do I reset my password?* | RAG over the KB |
| *Is my data encrypted?* | RAG + citations |
| *I was double charged — I want a refund* | billing agent + **HITL approval** |
| *Please cancel my account* | account agent + **HITL approval** |
| *What plan am I on?* | account agent (mock data layer) |
| *My name is Sam and I prefer brief answers* → New conversation → *Do you remember me?* | **long-term memory** across threads |

Switch the **Customer** in the sidebar to see memory isolation between customers (within a single backend run).

---

## Tests

```bash
pytest
```

Tests **skip automatically** when `GROQ_API_KEY` is missing or the FAISS KB index hasn't been built, so the suite never hard-fails. With both present, they cover routing accuracy, KB retrieval relevance, and full e2e flows (RAG, cross-thread memory, refund HITL).

---

## Configuration

All via `.env` (see `.env.example`): `GROQ_API_KEY`, models, embedding model/dims, retrieval `k`, RAG retries, summarization thresholds, optional `TAVILY_API_KEY` (web fallback), optional LangSmith tracing, and `FAISS_INDEX_PATH`. The Streamlit UI reads `API_URL` (default `http://localhost:8000`).

## Going to production later

- **Durable memory**: swap `InMemorySaver`/`InMemoryStore` in `app/persistence.py` for the SQLite or Postgres variants (notebook 16) — the graph/node code is unchanged.
- **Scaling the KB**: swap FAISS for a managed vector DB in `app/retrieval.py`.
- See `../ROADMAP.md` Phase 10 + stretch goals (auth, eval harness, PII redaction).

---

Built as the capstone for the LangGraph + RAG + Agentic AI curriculum. 🚀
