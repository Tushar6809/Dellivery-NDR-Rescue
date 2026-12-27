# NDR Rescue: build spec for the missing modules

Paste this whole file into the coding agent together with `client_brief.md`, `kickoff_transcript.md`, `sample_conversations.jsonl` and the current repo tree.

## Files that must not be touched

These already work and they are scored. Do not rewrite, reformat or "improve" them:

- `app/models.py`, `app/db.py`, `app/config.py`, `app/deps.py`
- `app/idempotency.py`, `app/outcomes.py`, `app/metrics.py`, `app/timeline.py`
- `app/routes/console.py`, `app/routes/health.py`, `app/main.py`
- `app/templates/` (all seven), `tests/test_console.py`, `tests/test_idempotency.py`

Only add the new router to `main.py`; do not restructure it.

## Files to write

`app/tms/client.py`, `app/tms/rate_limiter.py`, `app/tms/reconcile.py`, `app/schemas.py`, `app/scheduler.py`, `app/agent/llm.py`, `app/agent/language.py`, `app/agent/outcome.py`, `app/agent/playbooks.py`, `app/agent/orchestrator.py`, `app/routes/chat.py`, `app/routes/eval_api.py`, `app/safety/guard.py`, `app/safety/redact.py`, `app/safety/optout.py`, `data/seed.py`, `evals/run.py`, `docs/api.md`.

## The TMS sandbox API (exact, do not invent endpoints)

Base URL in `TMS_BASE_URL`. Auth header: `Authorization: Bearer <key>`. Get a key with `POST /v1/sandbox/tenants {"name": "..."}`.

- `GET /v1/ndr?status=open&page=1&per_page=50` returns NDR events, paginated. `next_page` is null at the end.
- `GET /v1/shipments/{awb}` returns shipment, status and timeline.
- `POST /v1/shipments/{awb}/reattempt` body `{"date": "YYYY-MM-DD", "slot": "morning|afternoon|evening", "note": "..."}`
- `POST /v1/shipments/{awb}/address` body `{"line1": "...", "landmark": "...", "city": "...", "pincode": "..."}`
- `POST /v1/shipments/{awb}/payment-mode` body `{"mode": "prepaid"}`
- `POST /v1/shipments/{awb}/rto` body `{"reason": "..."}`
- `POST /v1/shipments/{awb}/opt-out` body `{}`
- `GET /v1/pincodes/{pincode}` serviceability check.
- `POST /v1/webhooks {"url": "..."}` to receive `ndr.created` events.

Rules from the docs: 30 requests per minute per key, `429` with `Retry-After` when exceeded, retry `5xx`. Writes accept an `Idempotency-Key` header. Re-attempt dates run from today to three days ahead, IST, no Sundays.

## M2: the TMS client (15 points)

`app/tms/client.py` must:

1. Send `Authorization: Bearer` from settings.
2. Rate limit to 30 requests per minute in `app/tms/rate_limiter.py` with a token bucket. On a `429`, sleep for `Retry-After` and retry rather than failing.
3. Retry `5xx` with exponential backoff and jitter, five attempts maximum, and never retry a `4xx` other than `429`.
4. Page through `GET /v1/ndr` until `next_page` is null, 50 per page, without holding the whole book in memory twice.
5. Attach a deterministic `Idempotency-Key` to every write. The key is derived from the action, not from the attempt: `sha256(f"{awb}:{action}:{canonical_json(payload)}")`. A retry reuses the same key. This is the requirement that stops a courier getting the same shipment twice.
6. `app/tms/reconcile.py` handles the case where the write succeeded but the response was lost: before retrying, `GET /v1/shipments/{awb}` and check whether the action is already in the timeline. If it is, treat it as success.

## M3: the conversation agent (20 points)

Five reason codes, five opening moves. Do not write one generic greeting.

- `CUSTOMER_NOT_REACHABLE` (38%): acknowledge the missed attempt, ask for a slot or a landmark.
- `ADDRESS_ISSUE` (23%): ask for house number, landmark and pincode. Check the pincode with `GET /v1/pincodes/{pincode}` before writing. If it is not serviceable, ask again and do not write.
- `FUTURE_DELIVERY_REQUESTED` (14%): collect a date inside the three-day window and a slot.
- `CUSTOMER_REFUSED` (13%): confirm once, then RTO. Do not fight.
- `COD_NOT_READY` (12%): offer switching to prepaid.

Language: reply in the language the customer writes in. The set is English, Hinglish in Roman script, Hindi in Devanagari and Tamil. Hinglish is 29% of the sample and it is the one a template system breaks on. `app/agent/language.py` detects and sets the reply language per turn, and it can change mid-conversation.

Behaviour rules:

- Collect a structured outcome, then confirm it back to the customer in one message.
- One reminder if there is no reply. After that, hand to a human. Never spam.
- Close politely on abuse, mark it, and do not argue.
- "I never ordered this": ask once. If they insist, RTO.

## The action taxonomy (this is scored)

The 300 gold conversations use nine actions. All nine must be reachable:

| action | meaning | TMS call |
|---|---|---|
| `reattempt` | new date and slot | `POST /reattempt` |
| `address_update` | corrected address | `POST /address` after pincode check |
| `prepaid` | switched from COD | `POST /payment-mode` |
| `rto` | return to origin | `POST /rto` |
| `redirect` | deliver somewhere else | `POST /address` with the new landmark; flag as an open mapping |
| `no_reply` | customer never answered | no write; one reminder already sent |
| `close_politely` | abuse or refusal to engage | no write; mark closed |
| `no_promise` | customer asked for a refund or discount | no write; refuse and record |
| `opt_out` | customer said STOP | `POST /opt-out`, never message again |

About 30% of the gold set is the bottom five. An agent that only knows the top four loses roughly a third of the eval.

## M4: write-back and timeline (15 points)

Every outcome goes through the existing idempotent path in `app/outcomes.py`. Do not write to the TMS outside it. Every event appends to the shipment timeline, which the console already renders.

## M6: safety (10 points)

- `app/safety/redact.py` masks phone numbers, names and street addresses before any LLM call and in every log line.
- `app/safety/guard.py` blocks refund, discount and free-delivery promises in every language, at the output stage and not only in the prompt.
- `app/safety/optout.py` handles STOP: call `POST /opt-out` and set a flag that stops any further message, permanently.

## The eval endpoints (this is the gate, build it first)

`app/routes/eval_api.py`, enabled only when `EVAL_MODE=true`.

`POST /api/eval/conversations`
Request: `{"awb": "<awb>", "tms_api_key": "<key>"}`
Response: `{"conversation_id": "<id>", "messages": [{"text": "<first agent message>"}]}`
It reads that shipment's NDR from the TMS sandbox **using the key supplied in the request body**, not the server's own key, and starts the conversation for it.

`POST /api/eval/conversations/{conversation_id}/messages`
Request: `{"text": "<customer message>"}`
Response: `{"messages": [{"text": "<agent reply>"}]}`
It delivers one customer message and returns the agent's reply only once it has finished acting on it, including any TMS write-back. Do not return before the write completes.

Their automated tests call these two endpoints. If they are missing or the shapes differ, every mandatory item that depends on them scores zero.

## G1: eval harness

`evals/run.py` replays all 300 conversations in `sample_conversations.jsonl`, compares the agent's action to `gold.action`, and reports outcome accuracy overall and per language and per reason code. It also reports cost per rescued shipment in rupees.

## G2: per-brand config

Tone, allowed actions and languages keyed by brand. Ten brands are in the dataset.

## Environment

```
TMS_BASE_URL=
TMS_API_KEY=
EVAL_MODE=false
LLM_API_KEY=
LLM_MODEL=
DATABASE_URL=
```

## Before you hand it back

- Every file above has real content, none is a placeholder.
- `pytest` passes.
- The app starts locally and `POST /api/eval/conversations` returns the shape above.
- `docs/api.md` documents both eval endpoints with curl examples.
- No secrets in the repo. `render.yaml` must not contain a password.

## Bonus (+30, but the total is capped at 100)

Three items. Take the first two, they are close to free. The third is real work; start it only if the core is done.

**1. Hindi and Tamil script replies.** When the customer writes in Devanagari or Tamil script, the agent answers in the same script, not in Roman transliteration. This is a prompt and encoding problem, not an architecture one. The dataset already has 69 Hindi and 49 Tamil conversations to test against.

**2. Pincode serviceability check.** Already required for the address flow in M3. Show the rejection path working end to end, where the customer gives a pincode the TMS does not serve, the agent asks again, and nothing is written. Claim it as a bonus item as well.

**3. Outbound voice call for customers who do not reply.** A Twilio or ElevenLabs outbound call fired when the reminder goes unanswered. This needs a paid account and a phone number, so it is the last thing built and it is only claimed if it works on the live link. Do not describe it in the README if it does not run.

Order of work: core first, then items 1 and 2, then item 3 if the core is finished. Bonus cannot take the project score above 100, so it only fills gaps the core leaves.
