# Meridian Assistant

Backend for Meridian Bank's digital assistant. An LLM classifies each chat message and can look up the customer's balances, recent payments or the fee schedule while it does. Disputes are accepted right away and enriched in the background, with retries. It runs on a keyword-based mock model by default, so you don't need any API keys, and a small React console in `frontend/` lets you drive the whole thing from a browser.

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

The console lets you create customers, accounts and card payments, chat as one of those customers, and file disputes while they move through the pipeline. Building it needs Node 20.19+:

```bash
cd frontend && npm install && npm run build && cd ..
MOCK_LATENCY_SECONDS=1 python -m app      # UI at http://127.0.0.1:8000/
```

`MOCK_LATENCY_SECONDS` just slows the mock down so you can see `QUEUED` and `RUNNING` for a moment. `docker compose up --build` builds the UI as well. While editing it, run `npm run dev` in `frontend/`: it serves the UI on :5173 with live reload and forwards API calls to :8000.

The Chat tab lists each customer's past conversations. Pick one to carry on, or start a new session. After a page refresh it reopens the conversation that was used last.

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

Saved chats can be read back per customer. Both calls return up to 50 items; pass `offset` for older sessions and `before=<turn_id>` for older messages:

```bash
curl 'localhost:8000/assistant/sessions?customer_id=<customer_id>'
curl 'localhost:8000/assistant/sessions/s1?customer_id=<customer_id>'
```

## Configuration

Environment variables, or a `.env` file (`.env.example` lists everything).

| Variable | Default | |
|---|---|---|
| `HOST`, `PORT` | `127.0.0.1`, `8000` | |
| `LLM_PROVIDER` | `mock` | `mock`, `openai`, `ollama` or `anthropic` |
| `LLM_MODEL` | per provider | `gpt-5.4-mini`, `llama3.2`, `claude-opus-5` |
| `OPENAI_API_KEY`, `ANTHROPIC_API_KEY` | | only for those providers |
| `MOCK_FAILURE_RATE` | `0.2` | |
| `MOCK_LATENCY_SECONDS` | `0` | extra delay per mock call, handy for demos |
| `WORKER_COUNT`, `MAX_ATTEMPTS` | `4`, `3` | |
| `DATABASE_PATH` | `meridian.db` | |

For a local model: `ollama pull llama3.2`, then `LLM_PROVIDER=ollama python -m app`. Very small models, like the 1B Llama, often don't return valid JSON and end up on the fallback reply.

## Architecture

```
POST /customers/...      -> CustomerStore (SQLite: customers, accounts, transactions)
POST /assistant/chat     -> TriageService -> LLMProvider
                                          -> BankTools (read CustomerStore + fee schedule)
                                          -> ChatStore (SQLite: chat_sessions, chat_turns)
GET  /assistant/sessions -> ChatStore
POST /disputes           -> DisputeService -> JobStore (SQLite)
                                           -> WorkerPool (asyncio.Queue + N workers)
                                                -> DisputeEnricher -> LLMProvider
```

- `app/llm`: the `LLMProvider` interface, `MockLLMProvider`, and `RealLLMProvider` with two implementations: `OpenAIProvider` (OpenAI and Ollama) and `AnthropicProvider`.
- `app/chat`: the triage service, the bank tools, the chat history store, and the chat and history routes.
- `app/disputes`: job store, worker pool, enrichment, and the `/disputes` and `/stats` routes.
- `app/customers`: customer, account and card payment endpoints. Money is stored as integer cents, and a payment and its debit happen in one SQL transaction.
- `frontend/`: the React demo console, served by FastAPI at `/` once built.

Each chat message is saved before the model is called, so a restart doesn't lose the conversation; a turn that was still running when the process stopped shows up as interrupted. Only the last five successful turns of a session go back to the model. Fallback replies stay in the transcript but are left out of that context, so the model never sees its own failed answers as examples.

## Design decisions

1. Storage is SQLite because it ships with Python, survives restarts, and its `UNIQUE(transaction_id)` constraint makes idempotent submission a single `INSERT ... ON CONFLICT DO NOTHING` with no app-level locking. A resubmitted transaction gets the existing job back (200), or a 409 if another customer owns it.
2. The database is the source of truth and the in-memory queue only carries job ids. A worker has to claim a job with a conditional update (`QUEUED -> RUNNING`) before running it, so an id queued twice still runs once. Jobs left `RUNNING` by a crash go back in the queue on startup.
3. Providers make one model call and turn SDK errors into timeouts, unavailable errors (both retryable) or bad requests (not retryable). SDK retries are off, so the retry policy lives in one place. Chat gets one corrective retry and then falls back to `GENERAL_FAQ` with confidence 0.0, so a model failure never becomes a 500. Workers retry up to 3 times with exponential backoff and jitter, but a bad API key fails the job at once.
4. Tools are read-only and the model never picks whose data it reads: `customer_id` always comes from the request. The tool loop stops after 3 rounds. When the model asks for several lookups in one round, they go to a small thread pool together, which keeps the blocking SQLite reads off the event loop. The reads still take turns on the one connection.
5. Every reply goes through Pydantic, even when the provider enforces a schema (JSON-schema output on OpenAI/Ollama, structured outputs on Anthropic). Not every OpenAI-compatible server honours the schema, and small local models drift.

## Trade-offs and next steps

- Apart from the chat tool lookups, SQLite calls run on the event loop. That's fine at this load. Past one process I'd move to Postgres and give jobs an explicit owner, so a second instance can't pick up work another one is still running.
- A worker holds its slot while it backs off. Scheduling the retry as a delayed re-queue would free it.
- Turns in the same chat session are serialized with an in-process lock, so several app processes would need a shared lock instead. Saved transcripts have no retention policy yet, and they keep only the names of the tools used, not their arguments or results.
- `customer_id` is trusted as sent, for chat and the history endpoints alike. Real traffic should take identity from auth, and the demo UI would sit behind a login instead of a customer dropdown.
- `POST /disputes` keeps the brief's contract and doesn't check the transaction against stored payments. The UI only offers the customer's own payments, but the API would need that check before real use.
- Missing: metrics (fallback rate, retries, latency per provider) and an eval set of labelled chat transcripts to tune the prompts against.

## How AI tools were used

I used Claude Code throughout. I chose the storage and the LLM providers and reviewed each feature commit. Claude Code proposed the rest of the design and wrote most of the code and tests. It also checked SDK behaviour against the installed packages, which caught two things I would have missed: Anthropic needs thinking blocks passed back with tool results, and Ollama stops calling tools when its output is constrained to a JSON schema. I ran the service against a local Ollama model to check the real provider path end to end. The React demo console was added afterwards in the same way. Later I used Codex to add the saved chat sessions, the conversation list in the UI and the parallel tool lookups.
