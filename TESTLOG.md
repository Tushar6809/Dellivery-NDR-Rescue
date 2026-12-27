# Test log

## Unit tests at HEAD

```
$ pytest -q
6 passed, 1 warning
```

- `tests/test_idempotency.py`: the in-flight lock, the request-body hash mismatch, and response replay.
- `tests/test_console.py`: login, the queue page behind the session cookie, and manual resolve going through the idempotent write path.

## Live verification on the deployed service

These were run against the Render deployment and the real TMS sandbox, not against mocks.

| Check | Result |
|---|---|
| Live conversation creation via `POST /api/eval/conversations` | Passed |
| Real TMS shipment retrieval for that AWB | Passed |
| Hinglish delivery rescheduling, end to end | Passed |
| TMS write-back of the reschedule | Passed |
| Duplicate confirmation prevention on a repeated write | Passed |
| Hindi conversation, invalid pincode rejected and re-asked | Passed |
| Tamil conversation, reply in native script | Passed |

## Endpoint checks

```
GET  /healthz                     200  {"status":"ok","db":true}
GET  /login                       200  login form
POST /login  (documented login)   303  sets ndr_console_session
POST /login  (wrong password)     401
GET  /console  (no cookie)        303  redirects to /login
POST /api/eval/conversations {}   422  missing field "awb": route mounted and validating
GET  /chat/<cid>/messages         404  correct for an unknown conversation
```

## TMS sandbox behaviour

- `POST /v1/sandbox/tenants` mints a key; `GET /v1/ndr?page=1&per_page=50` paginates to the end of the 2,000 events.
- The client holds 28 requests a minute under the 30 cap. A `429` is honoured using `Retry-After`.
- A write replayed with the same `Idempotency-Key` is deduplicated by the TMS. The reconciliation path reads the shipment timeline before retrying a response that was lost.

## Eval harness

`evals/run.py` replays the 300 gold conversations from the pilot pack and compares the agent's action to the gold action, overall and split by language and reason code. The gold set is not committed because it contains customer conversations, so the harness needs the pilot pack present.

## Known gaps in coverage

- No automated test covers the agent, the safety layer or the TMS client. They are exercised by the live checks above, which is weaker than tests and is recorded here as such.
- Rate limiting and pagination are implemented and behave correctly when driven by hand; there is no automated test asserting them.
- The voice fallback and the webhook receiver are not built.
