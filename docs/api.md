# NDR Rescue API

Use a single worker. The original application is composed with the chat and evaluation
routers at this entry point. The unchanged main module alone does not expose them.
Set DATABASE_URL, SESSION_SECRET and CONSOLE_PASSWORD securely. Use an isolated sandbox.
Export EVAL_MODE explicitly in the process environment. Without true the eval routes are absent.

~~~sh
export TMS_BASE_URL=https://d2fx6o52qv8n2b.cloudfront.net
export EVAL_MODE=true
uvicorn app.routes.chat:app --workers 1 --port 8000
~~~

## Start a conversation

POST /api/eval/conversations uses the caller's tenant key for the open NDR lookup and
every subsequent operation. Set TMS_API_KEY and AWB in the calling shell.

~~~sh
curl -sS http://localhost:8000/api/eval/conversations \
  -H 'Content-Type: application/json' \
  -d "{\"awb\":\"$AWB\",\"tms_api_key\":\"$TMS_API_KEY\"}"
~~~

Example response

~~~json
{"conversation_id":"abc123","messages":[{"text":"Would you like to switch to prepaid?"}]}
~~~

Use the returned ID as CID. Reopening the same tenant event resumes it without a duplicate greeting.
Keys stay in process memory. After restart, start again using the original tenant key.

## Send a turn

POST /api/eval/conversations/{conversation_id}/messages waits for all required writes and reconciliation.

~~~sh
curl -sS "http://localhost:8000/api/eval/conversations/$CID/messages" \
  -H 'Content-Type: application/json' -d '{"text":"Yes"}'
~~~

~~~json
{"messages":[{"text":"Confirmed and updated."}]}
~~~

STOP suppresses replies, including the acknowledgement, and returns {"messages":[]}.
Takeover also suppresses automated replies. Unknown sessions return 404, invalid
requests 422, and unconfirmed TMS operations 502. The chat page is /chat/{conversation_id}.
Treat the random conversation URL as private. The existing database keys shipments by AWB,
so isolate databases for tenants with overlapping AWBs.

## Operations and replay

Run python -m data.seed with a server TMS_API_KEY to import open pages. Pass an
NDR JSONL path instead for offline seeding. The app checks every minute for unanswered
openings, reminds once, then escalates after another REMINDER_AFTER_HOURS interval.

Run python -m evals.run path/to/pilot.zip or supply sample_conversations.jsonl.
The reference Monday is 2026-12-21 IST. Override with --day YYYY-MM-DD.
Offline replay uses deterministic decisions and assumes syntactically valid PINs are served.
It scores actions only. An unrelated question redirects the topic without an address write.
An explicit location redirect uses the address endpoint after confirmation and records OPEN_MAPPING.
Supply --total-inr with the measured cost for all turns. The default zero represents no paid
inference in offline mode. The denominator counts correctly classified rescue actions,
not confirmed deliveries. No voice provider is connected.
