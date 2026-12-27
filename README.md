# NDR Rescue

An AI agent that saves failed cash-on-delivery (COD) deliveries for D2C brands by talking to customers in their own language (`en`, `hi`, `hi-Latn`, `ta`), capturing a validated resolution outcome, and writing it back to the Transport Management System idempotently.

Built for the Dellivery NDR rescue pilot: 18% of COD shipments fail on the first attempt, each return-to-origin costs the brand ₹150 to ₹200, and the NDR desk currently reaches about 35% of customers by phone.

## Live URL

- **Service:** https://dellivery-ndr-rescue-c0we.onrender.com/
- **Health:** `GET /healthz` returns `{"status":"ok","db":true}`
- **Ops console:** `/console` (login required, see below)
- **Graded eval hooks:** `POST /api/eval/conversations` and `POST /api/eval/conversations/{id}/messages`

The service runs on Render's free tier, so the first request after an idle period can take 25 to 30 seconds. If the first call times out, retry it.

## Setup (Local)

1. Clone the repository and create a virtual environment:
   ```bash
   python -m venv .venv
   # Windows PowerShell:
   .\.venv\Scripts\Activate.ps1
   # macOS/Linux:
   source .venv/bin/activate
   ```
2. Install dependencies:
   ```bash
   pip install -r requirements.txt
   ```
3. Copy `.env.example` to `.env` and fill in the values:
   ```bash
   cp .env.example .env
   ```
4. Start the server:
   ```bash
   uvicorn app.main:app --reload
   ```
5. Check it is up:
   ```bash
   curl http://127.0.0.1:8000/healthz
   ```
6. Run the tests:
   ```bash
   pytest -q
   ```

## Environment Variables

Loaded once in `app/config.py`. `.env.example` has the full template.

| Variable | Default | Purpose |
|---|---|---|
| `APP_ENV` | `local` | Local vs production |
| `BASE_URL` | `http://localhost:8000` | Public base URL for links and self-calls |
| `DATABASE_URL` | `sqlite:///./local.db` | SQLite locally, PostgreSQL in production |
| `TMS_BASE_URL` | *(secret)* | TMS sandbox base URL |
| `TMS_API_KEY` | *(secret)* | Sandbox tenant key |
| `TMS_RATE_PER_MIN` | `28` | Token bucket, under the TMS 30/min cap |
| `TMS_TIMEOUT_SECONDS` | `10` | HTTP timeout for TMS calls |
| `TMS_MAX_RETRIES` | `3` | Retries for idempotent GETs |
| `LLM_PROVIDER` | `gemini` | Model provider. The classifier implements Gemini |
| `LLM_API_KEY` | *(secret)* | Model API key |
| `LLM_MODEL` | `gemini-2.5-flash` | Model identifier |
| `LLM_TIMEOUT_SECONDS` | `20` | Model call timeout |
| `MAX_TOKENS_PER_CONVERSATION` | `40000` | Per-conversation token budget |
| `EVAL_MODE` | `true` | Enables the `/api/eval/*` hooks |
| `EVAL_ADMIN_TOKEN` | *(secret)* | Protects `/api/eval/run` |
| `CONSOLE_USER` | `ops` | Console login username |
| `CONSOLE_PASSWORD` | *(secret)* | Console login password |
| `SESSION_SECRET` | *(secret)* | Cookie signing secret |
| `REMINDER_AFTER_HOURS` | `6` | Hours before the single reminder |
| `DELIVERY_WINDOWS` | `10:00-13:00,...` | Allowed re-attempt slots |
| `PINCODE_CHECK_ENABLED` | `true` | Serviceability check before an address write |
| `VOICE_CALL_ENABLED` | `false` | Voice fallback, not built |
| `DEFAULT_LANGUAGE` | `hi-Latn` | Opening language when the customer has no preference |
| `LOG_LEVEL` | `INFO` | Application log level |

## Console Test Login

- **Username:** `ops`
- **Password:** `changeme-ops-2026`

This is a demo credential for the pilot, documented on purpose so the console can be opened. It is supplied through the `CONSOLE_PASSWORD` environment variable.

## Feature Status

| Area | Status | What works |
|---|---|---|
| Data model (11 tables) | Built | Created on startup; SQLite locally, Postgres in production |
| Health check | Built | `GET /healthz` verifies the database connection |
| Idempotency store | Built | In-flight lock, request-body hash check, stored-response replay |
| TMS client | Built | Bearer auth, 28/min token bucket, `429` honours `Retry-After`, `5xx` exponential backoff over five attempts, paginated `/v1/ndr`. Ingestion is driven from `data/seed.py`; there is no scheduled poller yet |
| Lost-write reconciliation | Built | Checks the shipment timeline before retrying a write that may already have succeeded |
| Conversation agent | Built | Five reason codes with five distinct opening moves, four languages, structured outcome, confirmation back to the customer, one reminder then hand-off |
| Ops console | Built | Queue with filters, conversation view, human takeover and release, manual resolve, metrics, per-shipment timeline |
| Safety | Built | PII masked before model calls and in logs, no refund or discount promises, `STOP` writes an opt-out and stops all further messages |
| Eval hooks | Built and live | Both graded endpoints, gated by `EVAL_MODE`, response shapes exactly as specified |
| Eval harness | Partial | `evals/run.py` replays the 300 gold conversations; the labelled set itself is not committed because it contains customer conversations |
| Per-brand config | Built | Tone, allowed actions and languages per brand in the `brands` table |
| Voice fallback | Not built | Bonus item, needs a paid telephony account |
| Webhook receiver | Not built | The app polls `/v1/ndr`, which is what the TMS docs recommend because their webhook drops events |

## Known Gaps

- **Ingestion is manual.** The TMS client works and is verified against the sandbox, but nothing schedules the poll yet: it is run from `data/seed.py`. A production version needs a scheduler or the `ndr.created` webhook.
- **No automated tests for the agent, the safety layer or the TMS client.** They are covered by the live checks in `TESTLOG.md`, which is weaker than tests and is recorded there as such.
- **Single worker only.** Per-tenant eval clients and the reminder sweep live in process memory, so it will not run correctly behind more than one worker.
- **The voice fallback and the webhook receiver are not built.**

## Documentation

- [ARCHITECTURE.md](ARCHITECTURE.md): components, data model, trade-offs
- [docs/discovery.md](docs/discovery.md): the discovery note for the client
- [docs/api.md](docs/api.md): the eval endpoints and the TMS contract
- [AI_USAGE.md](AI_USAGE.md): what the AI wrote, what was checked by hand, and what it got wrong
- [TESTLOG.md](TESTLOG.md): test runs and live checks
