# NDR Rescue

An AI agent that saves failed cash-on-delivery (COD) deliveries for D2C brands by conversing with customers in their preferred language (`en`, `hi`, `hi-Latn`, `ta`), capturing a validated resolution outcome, and writing it back idempotently to the Transport Management System (TMS).

## Live URL

- **Service:** `https://dellivery-ndr-rescue-c0we.onrender.com/` *(deploying via Render)*
- **Health Check:** `GET /healthz` -> `{"status":"ok","db":true}`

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
3. Copy `.env.example` to `.env` and fill in values as needed (defaults work out of the box with local SQLite):
   ```bash
   cp .env.example .env
   ```
4. Start the FastAPI server:
   ```bash
   uvicorn app.main:app --reload
   ```
5. Verify health check:
   ```bash
   curl http://127.0.0.1:8000/healthz
   ```
6. Run tests:
   ```bash
   pytest tests/test_idempotency.py -q
   ```

## Environment Variables

All environment variables are loaded once in `app/config.py` (`Settings`). See `.env.example` for the full template.

| Variable | Default / Example | Purpose |
|---|---|---|
| `APP_ENV` | `local` / `production` | Local vs production mode |
| `BASE_URL` | `http://localhost:8000` | Public base URL for links and self-calls |
| `DATABASE_URL` | `sqlite:///./local.db` | SQLite locally; PostgreSQL (`postgresql+psycopg://...`) in production |
| `TMS_BASE_URL` | `https://tms-sandbox.example.com` | TMS API base URL |
| `TMS_API_KEY` | *(secret)* | Sandbox tenant API key |
| `TMS_RATE_PER_MIN` | `28` | Token-bucket rate limit (under TMS 30/min cap) |
| `TMS_TIMEOUT_SECONDS` | `10` | HTTP timeout for TMS calls |
| `TMS_MAX_RETRIES` | `3` | Max retries for idempotent GET calls |
| `LLM_PROVIDER` | `gemini` | Model provider (`gemini` or `openai`) |
| `LLM_API_KEY` | *(secret)* | Model API key |
| `LLM_MODEL` | `gemini-2.5-flash` | Model identifier |
| `LLM_TIMEOUT_SECONDS` | `20` | Model call timeout |
| `MAX_TOKENS_PER_CONVERSATION` | `40000` | Per-conversation token budget |
| `EVAL_MODE` | `true` | Enables `/api/eval/*` hooks |
| `EVAL_ADMIN_TOKEN` | *(secret)* | Protects `/api/eval/run` |
| `CONSOLE_USER` | `ops` | Ops console login username |
| `CONSOLE_PASSWORD` | `changeme-ops-2026` | Ops console login password |
| `SESSION_SECRET` | *(secret)* | Cookie signing secret |
| `REMINDER_AFTER_HOURS` | `6` | Hours before single reminder |
| `DELIVERY_WINDOWS` | `10:00-13:00,13:00-18:00,18:00-21:00` | Allowed delivery slots |
| `PINCODE_CHECK_ENABLED` | `true` | Enables pincode serviceability check |
| `VOICE_CALL_ENABLED` | `false` | Optional voice fallback |
| `DEFAULT_LANGUAGE` | `hi-Latn` | Default opening language |
| `LOG_LEVEL` | `INFO` | Application log level |
| `SENTRY_DSN` | *(empty)* | Optional error tracking |

## Console Test Login

- **Username:** `ops`
- **Password:** `changeme-ops-2026`

*(Configured via `CONSOLE_USER` and `CONSOLE_PASSWORD`.)*

## Feature Status

| Area | Status | Notes |
|---|---|---|
| Repo layout & configuration (`config.py`, `db.py`) | Built | SQLite locally, Postgres-ready via `DATABASE_URL` |
| Data model (`models.py` — 11 tables) | Built | Tables created on startup via SQLModel |
| Health check (`GET /healthz`) | Built | Verifies DB connectivity |
| Idempotency key store (`app/idempotency.py`) | Built | `IN_FLIGHT` lock, body hash check, response replay |
| Render deployment (`render.yaml`, `Procfile`) | Built | Single web service |
| TMS client (`app/tms/*`) | Not built | Planned for Day 2 |
| Eval hooks (`/api/eval/*`) | Not built | Planned for Day 2 |
| Ops console & timeline (`app/routes/console.py`) | Not built | Planned for Day 3 |
| Conversation agent & scheduler (`app/agent/*`) | Not built | Planned for Day 4 |
| Safety (`app/safety/*`) | Not built | Planned for Day 5 |

## AI Usage Log

See [AI_USAGE.md](AI_USAGE.md) for details on AI-assisted code generation, manual verification, and observed issues.
