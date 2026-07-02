# 🛟 SupportCopilot

A customer-support copilot built with **LangGraph**, demonstrating the full curriculum: RAG, agentic RAG, multi-agent routing, human-in-the-loop, and short- + long-term memory. **FastAPI backend + React (Vite + Tailwind) frontend**, with **PostgreSQL** as the business data store.

> Capstone project for the LangGraph revision notebooks (see `../notebooks/` and `../ROADMAP.md`). Every concept lands somewhere in this codebase.

---

## What it does

- 💬 Multi-turn chat that **remembers within a conversation** (LangGraph checkpointer).
- 📚 Answers from a **knowledge base** via RAG over a **FAISS index** (hybrid BM25 + vector).
- 🔁 **Agentic RAG**: grades retrieved docs, rewrites the query, and **falls back to web search** when the KB can't help.
- 🧭 **Triage supervisor** routes each message to a specialist: billing / technical (RAG) / account / general. Reads about a customer's own plan/invoices route to the account/billing agents (the DB), not the KB.
- 🗄️ **Live PostgreSQL data**: customers, invoices, plans, account events. Agents answer **only from tool results** queried against Postgres — they never fabricate plan/price/invoice data.
- 👥 **Role-based access** (admin vs customer):
  - **Customer** — can only see/act on *their own* account. A deterministic guard refuses any request about another customer (by name **or** id) before the LLM can answer.
  - **Admin** — can look up **any** customer by name or id (`find_customer`, `get_customer_account`, `lookup_customer_invoices`).
- 🔐 **Human-in-the-loop, routed by role**: a customer's risky action (refund / plan change / cancel / reactivate) is **queued** in a `pending_approvals` table for an **admin** to approve; an admin's own risky action uses the inline approve/reject gate.
- 🧠 **Long-term memory**: remembers each customer **across sessions** with **semantic recall**.
- ✂️ Long threads are **summarized** to stay within the context window.

> **Persistence:** business data (customers/invoices/plans/approvals) lives in **PostgreSQL** via `DATABASE_URL`. The LangGraph conversation checkpointer and semantic store default to durable SQLite under `data/` (`PERSISTENCE_BACKEND=sqlite`). The FAISS KB index is saved to `data/faiss_index`.

## Architecture

```
                       ┌──────────────┐      HTTP       ┌────────────────────┐
   Browser  ──────────▶│ React + Vite │ ───────────────▶│   FastAPI (app/api)│
   (Customer / Admin)  │  (./frontend) │ ◀───────────────│ /chat /resume       │
                       └──────────────┘                 │ /admin/approvals …  │
                                                         └─────────┬──────────┘
                              role + target_customer_id  │ invoke / resume
                                                          ▼
   START → guardrails → recall_memory → triage ─┬→ billing_agent ──┐  (DB tools; HITL)
                                                ├→ account_agent ──┤  (DB tools; HITL)
                                                ├→ rag (subgraph) ─┤  (agentic RAG + web)
                                                └→ general ────────┘  (memory-aware chat)
                                                         ↓
                                          assess → finalize → summarize? → reflect → END

   Postgres (DATABASE_URL): customers · invoices · plans · account_events · pending_approvals
```

| Layer | File(s) |
|---|---|
| FastAPI backend (chat, resume, admin approvals, customer lookup) | `app/api.py` |
| React + Vite + Tailwind frontend — **/customer + /admin routes** | `frontend/` |
| Config / env (incl. `DATABASE_URL`, `pg_dsn`) | `app/config.py` |
| LLM (Groq, 2 tiers) | `app/llm.py` |
| Embeddings (local HF) | `app/embeddings.py` |
| **Postgres data layer** (customers/invoices/plans + approval queue) | `app/data_layer.py` |
| LangGraph persistence (checkpointer + semantic store) | `app/persistence.py` |
| Graph state | `app/state.py` |
| Long-term memory helpers | `app/memory.py` |
| KB retrieval (FAISS hybrid) | `app/retrieval.py` |
| Agent tools — self-scoped + **admin lookups** + role/scope guard | `app/tools.py` |
| ReAct runtime — role-aware HITL (inline vs queued) | `app/agent_runtime.py` |
| Triage / supervisor | `app/nodes/triage.py` |
| Agentic RAG subgraph | `app/nodes/rag.py` |
| Billing / account agents (role-aware tools + scope guard) | `app/nodes/billing_agent.py`, `account_agent.py` |
| Memory-aware chat + finalize | `app/nodes/common.py` |
| Summarization | `app/nodes/summarize.py` |
| Graph assembly | `app/graph.py` |
| DB seed (Postgres schema + large synthetic dataset) | `scripts/init_db.py` |
| DB inspector / connectivity check | `scripts/check_db.py`, `scripts/check_pg.py` |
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

cp .env.example .env          # then set GROQ_API_KEY=... and DATABASE_URL=...  (Windows: copy .env.example .env)
```

Get a free Groq API key at <https://console.groq.com>.

### Set up PostgreSQL

You need a reachable Postgres instance. Point `DATABASE_URL` at it in `.env`:

```
DATABASE_URL=postgresql+psycopg://USER:PASSWORD@localhost:5432/supportcopilot
```

Then verify connectivity and seed the database with a large synthetic dataset
(600 customers, ~1,700 invoices, 4 plans — all anonymized):

```bash
python scripts/check_pg.py            # confirm Postgres is reachable
python scripts/init_db.py             # create schema + seed data (idempotent)
# python scripts/init_db.py --reset   # drop & rebuild everything
python scripts/check_db.py            # inspect counts / sample rows
```

### Backend: one command

```bash
python run.py
```

This builds the KB index (first run) and starts FastAPI on `:8000`. The React
frontend runs separately (see below).

### Run the pieces yourself (two terminals)

```bash
# 1) build the KB index once
python -m scripts.ingest_kb

# 2) backend
uvicorn app.api:app --port 8000        # API docs at http://localhost:8000/docs

# 3) frontend (new terminal)
cd frontend
npm install                            # first time only
npm run dev                            # UI at http://localhost:5173
```

The Vite dev server proxies `/api/*` to the backend on `:8000`, so no CORS
config is needed. For production, `npm run build` emits static files to
`frontend/dist/` to serve behind any web server.

---

## Using the API directly (no UI)

Requests carry a `role` (`customer` | `admin`) and, for admins, an optional `target_customer_id`.

```bash
# Customer asks about their own account (reads live Postgres data)
curl -X POST http://localhost:8000/chat \
  -H "Content-Type: application/json" \
  -d '{"thread_id":"t1","customer_id":"cust-0003","role":"customer","message":"What plan am I on?"}'

# Admin looks up ANY customer by name
curl -X POST http://localhost:8000/chat \
  -H "Content-Type: application/json" \
  -d '{"thread_id":"t2","customer_id":"admin","role":"admin","message":"What plan is Riley Davis on?"}'

# A CUSTOMER refund request is QUEUED for admin approval (not executed):
curl -X POST http://localhost:8000/chat \
  -H "Content-Type: application/json" \
  -d '{"thread_id":"t3","customer_id":"cust-0003","role":"customer","message":"I was double charged, I want a refund"}'

# Admin reviews and resolves the queue:
curl http://localhost:8000/admin/approvals
curl -X POST http://localhost:8000/admin/approvals/1 \
  -H "Content-Type: application/json" -d '{"decision":"approve"}'
```

An **admin's own** risky action instead returns `status:"approval_required"` and is resolved inline via `/resume` (`decision: approve|reject`).

Interactive API docs (Swagger) are at <http://localhost:8000/docs>.

### Endpoints

| Endpoint | Purpose |
|---|---|
| `POST /chat` | Send a message (`role`, optional `target_customer_id`) |
| `POST /resume` | Resolve an inline (admin) HITL interrupt |
| `GET /admin/approvals` | List pending customer-requested actions |
| `POST /admin/approvals/{id}` | Approve/reject a queued action (executes on approve) |
| `GET /admin/customers?name=` | Look up customers by partial name |
| `POST /admin/policy*` | Behaviour-policy management (memory) |

---

## Things to try in the UI

Pick **Customer** or **Admin** in the sidebar role selector.

**Customer page** (scoped to your own account — set your customer ID, e.g. `cust-0003`):

| Message | Exercises |
|---|---|
| *What plan am I on?* | account agent → Postgres |
| *Show my invoices* | billing agent → Postgres |
| *How do I reset my password?* | RAG over the KB |
| *What plan is Riley Davis on?* | **scope guard** → refused (other customer) |
| *I was double charged — I want a refund* | **queued** for admin approval |
| *My name is Sam and I prefer brief answers* → New conversation → *Do you remember me?* | **long-term memory** across threads |

**Admin page** (query anyone; approve requests):

| Action | Exercises |
|---|---|
| *What plan is Riley Davis on?* | `find_customer` → `get_customer_account` |
| Pick a target customer in the sidebar, then *show this customer's invoices* | targeted lookup |
| **Pending approvals** tab → Approve/Reject | resolves queued customer actions against Postgres |

---

## Tests

```bash
pytest
```

Tests **skip automatically** when `GROQ_API_KEY` is missing or the FAISS KB index hasn't been built, so the suite never hard-fails. With both present, they cover routing accuracy, KB retrieval relevance, and full e2e flows (RAG, cross-thread memory, refund HITL).

---

## Configuration

All via `.env` (see `.env.example`): `GROQ_API_KEY`, **`DATABASE_URL`** (Postgres business data), models, embedding model/dims, retrieval `k`, RAG retries, summarization thresholds, optional `TAVILY_API_KEY` (web fallback), optional LangSmith tracing, `FAISS_INDEX_PATH`, and `PERSISTENCE_BACKEND` (LangGraph checkpointer: `sqlite` default | `memory`). The React frontend reaches the API through the Vite proxy at `/api` (configured in `frontend/vite.config.js`).

`DATABASE_URL` accepts a SQLAlchemy-style scheme (`postgresql+psycopg://…`); the data layer strips the `+psycopg` suffix automatically (`settings.pg_dsn`).

## Going to production later

- **Durable conversation memory**: the checkpointer/store default to SQLite (`PERSISTENCE_BACKEND=sqlite`); move them to Postgres via `langgraph-checkpoint-postgres` in `app/persistence.py` if you want a single datastore. The graph/node code is unchanged.
- **Auth**: the role selector is a simple local toggle — replace it with real authentication and derive `role` / `customer_id` from the session before production.
- **Scaling the KB**: swap FAISS for a managed vector DB in `app/retrieval.py`.
- See `../ROADMAP.md` Phase 10 + stretch goals (auth, eval harness, PII redaction).

---

Built as the capstone for the LangGraph + RAG + Agentic AI curriculum. 🚀
