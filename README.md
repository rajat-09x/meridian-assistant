# Meridian Assistant

Backend for Meridian Bank's digital assistant: LLM chat triage with read-only tool calls, plus a background pipeline that enriches transaction disputes. By default it uses a keyword-based mock LLM, so it runs offline without API keys. A small React console in `frontend/` drives the whole thing for demos.

## Running it

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python -m app                # http://127.0.0.1:8000/docs
```

Or `docker compose up --build`.

Tests:

```bash
pip install -r requirements-dev.txt
pytest
```

## Demo UI

A React console for creating customers, accounts and card payments, chatting as a customer, and filing disputes while watching them move through the pipeline. It needs Node 20.19+ to build:

```bash
cd frontend && npm install && npm run build && cd ..
MOCK_LATENCY_SECONDS=1 python -m app      # UI at http://127.0.0.1:8000/
```

The latency setting only slows the mock down so `QUEUED` and `RUNNING` stay visible for a moment. `docker compose up --build` builds the UI as well. For live reload while editing it, run `npm run dev` in `frontend/`; the UI runs on :5173 and forwards API calls to :8000.

Chat includes a per-customer conversation list. Sending the first message creates a saved
session; select an older conversation to continue it, or choose **New session** to start
another. Refreshing the page restores the customer's most recently updated conversation.
Older sessions and messages can be loaded in pages. The transcript survives server restarts
in the same SQLite database as accounts and disputes.

The model receives only the last five successful turns from the selected session. Fallback
responses are saved for display but excluded from model context. User messages are saved
before a model call; a request interrupted by shutdown or a crash is shown as interrupted
when the app restarts. The previous in-memory history cannot be backfilled into this store.

History APIs (both require `customer_id`):

```text
GET /assistant/sessions?customer_id=<id>&limit=50&offset=0
GET /assistant/sessions/<session_id>?customer_id=<id>&limit=50
GET /assistant/sessions/<session_id>?customer_id=<id>&limit=50&before=<turn_id>
```

Session lists are newest first. Transcript pages contain the newest matching turns in
chronological order; `has_more` indicates older turns are available. An unknown session for
the supplied customer returns 404. The API continues to accept arbitrary customer identifiers
as the assignment specifies; this scoping does not replace authentication.

## Trying it with curl

The database starts empty, so create a customer, an account and a card payment first:

```bash
curl localhost:8000/customers -H 'content-type: application/json' -d '{"name": "Asha Rao"}'
curl localhost:8000/customers/<customer_id>/accounts -H 'content-type: application/json' \
  -d '{"type": "checking", "opening_balance": 2500}'
curl localhost:8000/customers/<customer_id>/transactions -H 'content-type: application/json' \
  -d '{"account_id": "<account_id>", "merchant": "Amazon", "amount": 129.99}'
```

Then the endpoints from the brief:

```bash
curl localhost:8000/assistant/chat -H 'content-type: application/json' \
  -d '{"customer_id": "<customer_id>", "session_id": "s1", "message": "What is my balance?"}'

curl localhost:8000/disputes -H 'content-type: application/json' \
  -d '{"customer_id": "<customer_id>", "transaction_id": "<transaction_id>", "amount": 129.99,
       "dispute_reason": "Charged twice for the same order"}'

curl localhost:8000/disputes/<job_id>
curl 'localhost:8000/disputes?status=FAILED'
curl -X POST localhost:8000/disputes/<job_id>/retry
curl localhost:8000/stats
```

The mock fails about 20% of enrichment calls on purpose, so some jobs finish with `attempts` above 1 and a `last_error`.

## Configuration

Environment variables, or a `.env` file (`.env.example` lists everything).

| Variable | Default | |
|---|---|---|
| `LLM_PROVIDER` | `mock` | `mock`, `openai`, `ollama` or `anthropic` |
| `LLM_MODEL` | per provider | `gpt-5.4-mini`, `llama3.2`, `claude-opus-5` |
| `OPENAI_API_KEY`, `ANTHROPIC_API_KEY` | | only for those providers |
| `MOCK_FAILURE_RATE` | `0.2` | |
| `MOCK_LATENCY_SECONDS` | `0` | extra delay per mock call, handy for demos |
| `WORKER_COUNT`, `MAX_ATTEMPTS` | `4`, `3` | |
| `DATABASE_PATH` | `meridian.db` | |

For a local model: `ollama pull llama3.2`, then `LLM_PROVIDER=ollama python -m app`.

## Architecture

```
POST /customers/...  -> CustomerStore (SQLite: customers, accounts, transactions)
POST /assistant/chat -> TriageService  -> LLMProvider, tools (read CustomerStore + fee schedule)
                                     -> ChatStore (SQLite: chat_sessions, chat_turns)
POST /disputes       -> DisputeService -> JobStore (SQLite)
                                       -> WorkerPool (asyncio.Queue + N workers)
                                            -> DisputeEnricher -> LLMProvider
```

- `app/llm`: the `LLMProvider` interface, `MockLLMProvider`, and `RealLLMProvider` with two implementations: `OpenAIProvider` (OpenAI and Ollama) and `AnthropicProvider`.
- `app/chat`: triage service, persistent session store, tools, chat and history routes.
- `app/disputes`: job store, worker pool, enrichment, and the `/disputes` and `/stats` routes.
- `app/customers`: customer, account and card payment endpoints. Money is stored as integer cents, and a payment and its debit happen in one SQL transaction.
- `frontend/`: the React demo console, served by FastAPI at `/` once built.

## Design decisions

1. Storage is SQLite because it ships with Python, survives restarts, and its `UNIQUE(transaction_id)` constraint makes idempotent submission a single `INSERT ... ON CONFLICT DO NOTHING` with no app-level locking. A resubmitted transaction gets the existing job back (200), or a 409 if another customer owns it.
2. The database is the source of truth and the in-memory queue only carries job ids. A worker must claim a job with a conditional update (`QUEUED -> RUNNING`) before running it, so an id queued twice runs once. Jobs left `RUNNING` by a crash go back in the queue on startup.
3. Providers make one model call and turn SDK errors into timeouts, unavailable errors (both retryable) or bad requests (not retryable). SDK retries are off, so the retry policy lives in one place. Chat gets one corrective retry and then falls back to `GENERAL_FAQ` with confidence 0.0, so a model failure never becomes a 500. Workers retry up to 3 times with exponential backoff and jitter, but a bad API key fails the job at once.
4. Tools are read-only and the model never picks whose data it reads: `customer_id` always comes from the request. The tool loop is capped at 3 rounds. The three audited tools (`get_account_balance`, `get_recent_transactions`, `get_fee_schedule`) can run concurrently within a round through a shared four-thread executor. Results keep their original order and tool-call IDs. Unreviewed tools form sequential barriers; dependent work belongs in a later model round. The database lock still serializes SQLite access, so this keeps blocking lookups off the event loop without claiming parallel database execution. The executor is drained before SQLite closes.
5. Every reply goes through Pydantic, even when the provider enforces a schema (JSON-schema output on OpenAI/Ollama, structured outputs on Anthropic). Not every OpenAI-compatible server honours the schema, and small local models drift.

## Trade-offs and next steps

- Most SQLite calls run synchronously on the event loop; chat tool lookups run in the bounded thread pool. Beyond one process I'd move to Postgres and use explicit job ownership and recovery so a new instance cannot reclaim another instance's active work.
- A worker holds its slot while it backs off. Scheduling the retry as a delayed re-queue would free it.
- Chat sessions and turns are stored in SQLite, including final response metadata and fallback flags. Requests for the same customer/session are serialized with an in-process lock to preserve context order. Multiple server processes need distributed coordination. There is no transcript retention/deletion policy yet, and tool argument/result traces are not persisted. `customer_id` is trusted as sent; real traffic should take identity from auth, and the demo UI would sit behind a login instead of a customer dropdown.
- `POST /disputes` keeps the brief's contract and doesn't check the transaction against stored payments. The UI only offers the customer's own payments, but the API would need that check before real use.
- Missing: metrics (fallback rate, retries, latency per provider) and an eval set of labelled chat transcripts to tune the prompts against.

## How AI tools were used

I used Claude Code throughout. I chose the storage and the LLM providers and reviewed each feature commit. Claude Code proposed the rest of the design and wrote most of the code and tests. It also checked SDK behaviour against the installed packages, which caught two things I would have missed: Anthropic needs thinking blocks passed back with tool results, and Ollama stops calling tools when its output is constrained to a JSON schema. I ran the service against a local Ollama model to check the real provider path end to end. The React demo console was added afterwards in the same way.

Codex subsequently added persistent chat sessions, the conversation history UI, and bounded
concurrent execution for independent read-only tools, with regression tests for restart
recovery, context limits, customer scoping, session ordering, and tool execution.
