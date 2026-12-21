# Architecture

## Overview

NDR Rescue is a single-service FastAPI application backed by a relational database (SQLite locally, PostgreSQL in production via `DATABASE_URL`).

```
Customer / Eval Runner / Ops Console
                │
                ▼
         FastAPI (app/main.py)
     ┌──────────┼──────────┐
     ▼          ▼          ▼
 /healthz   /api/*     /console/*
                │
                ▼
   Orchestrator & Services (Day 2–5)
   ├── Idempotency Store (app/idempotency.py)
   ├── TMS Client & Reconciler (app/tms/*)
   └── SQLModel ORM (app/db.py, app/models.py)
                │
                ▼
      SQLite (local) / PostgreSQL (prod)
```

## Data Model (11 Tables)

Defined in `app/models.py` using SQLModel and created on startup via `init_db()`:

1. `brands` — per-brand tone, allowed actions, and enabled languages.
2. `shipments` — parcel details keyed by `awb`, payment mode, and status.
3. `ndr_events` — failed delivery events from the TMS (`tms_event_id` unique).
4. `conversations` — per-customer conversation state machine, language, turn cap, takeover flag.
5. `messages` — ordered (`seq`) inbound/outbound messages.
6. `outcomes` — structured outcome (`conversation_id` unique) with confidence, evidence quote, and TMS write status.
7. `timeline_events` — per-shipment audit trail (`TMS_WRITE_ATTEMPTED` before, result after).
8. `idempotency_keys` — deterministic action keys, sha256 `request_hash`, `IN_FLIGHT`/`SUCCEEDED`/`FAILED` state, stored response.
9. `opt_outs` — phone-level `STOP` opt-out registry.
10. `eval_runs` — evaluation run metadata, metrics, and frozen criterion.
11. `eval_results` — per-sample evaluation results.

## Key Trade-offs

1. **FastAPI over Next.js:** Avoids serverless timeouts and React/RSC complexity for retries, scheduling, and backend workflows.
2. **PostgreSQL in production over SQLite:** Render's ephemeral filesystem wipes local SQLite files on restart; one `DATABASE_URL` env var switches between SQLite locally and Postgres in production.
3. **Deterministic playbooks over fully autonomous agent:** Code owns state transitions, allowed outcomes, and TMS writes; the LLM only extracts structured fields and drafts replies.
4. **Server-rendered console (Jinja2 + HTMX) over SPA:** Minimal JS, fast to build and operate.
5. **Reconciliation over blind retry:** Lost responses on writes are reconciled against TMS state before any retry, preventing double reschedules.
