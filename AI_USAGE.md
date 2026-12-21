# AI Usage Log

## What the AI Wrote

- Day 1 scaffolding: repository layout, `app/config.py`, `app/db.py`, `app/models.py` (all 11 SQLModel tables), `app/routes/health.py`, `app/idempotency.py`, `tests/test_idempotency.py`, `render.yaml`, `Procfile`, and initial documentation.

## What Was Checked by Hand

- Verified `.gitignore` has `.env` on line 1.
- Verified all 11 tables and columns in `app/models.py` match Section 4 of `AccioJob-Round2-Build-Spec.md`.
- Verified all 25 environment variables in `app/config.py` and `.env.example` match Section 11 of the spec.
- Ran `pytest tests/test_idempotency.py -q` and verified `GET /healthz` locally.

## Real Failure / Catch

*(To be updated as development progresses through Days 2–6.)*
