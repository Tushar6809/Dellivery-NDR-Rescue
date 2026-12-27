# Test log

## Unit tests at HEAD

```
$ pytest -q
12 passed
```

- `tests/test_idempotency.py`: 3 passed covering request-body conflicts, response replay and database health.
- `tests/test_console.py`: 9 passed covering login and redirects, queue filters, takeover, manual write-back with mocked TMS responses, failure handling, reminder handoff, address checks, demo isolation and the resolved/contacted percentage.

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

- The console tests exercise parts of the agent and TMS client. Full multilingual conversations and safety behaviour still need dedicated automated coverage.
- Rate limiting and pagination are implemented and behave correctly when driven by hand; there is no automated test asserting them.
- The voice fallback and the webhook receiver are not built.
