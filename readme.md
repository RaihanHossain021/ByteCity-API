# Night Watch — Real-Time Fraud Rule Engine

## Judges: how to check the deployed API

**Base URL:** https://bytecity-api.onrender.com

This service exposes an API with no homepage. Opening the base URL at `/`
returns HTTP 404 with `{"detail":"Not Found"}`; that response is expected.

1. Open **[GET /health](https://bytecity-api.onrender.com/health)**. A healthy
   service returns HTTP **200** and `{"status":"ok"}`.
2. Open **[interactive API documentation](https://bytecity-api.onrender.com/docs)**
   to inspect the available endpoints.
3. Send banking events as **POST** requests with a JSON body to
   `https://bytecity-api.onrender.com/decide`. Opening `/decide` in a browser sends
   GET and returns **405 Method Not Allowed**. Start each night with a valid
   `SESSION_START`; its `config.rules` contains the initial English ruleset.
   `/decide` reads raw JSON, so Swagger does not provide an event-body form;
   use the replay tool, curl, or another HTTP client to send events.

Quick health check:

```bash
curl -i https://bytecity-api.onrender.com/health
```

From a local checkout with dependencies installed, run the official practice night:

```bash
python scripts/replay.py nights/night0.json --url https://bytecity-api.onrender.com
```

For official and custom nights, fresh uncached rules, and concurrent balance checks:

```bash
python scripts/verify.py --url https://bytecity-api.onrender.com --cold-compiler
```

The verifier uses fresh session IDs and reports differences with a nonzero exit
code on failure. Gemini availability is required for English-rule compilation;
provider timeouts can return `422 {"error":"COMPILATION_FAILED"}` even while
`/health` is healthy. Intermittent compilation failures remain a known limitation.

Byte City Bank's real-time rule engine for the **RUET CSE Fest 2K27 Byte City AI Hackathon (Mission 01: Night Watch)**.

The service receives every event of a simulated banking night, puts the events back in order, keeps each account's ledger, compiles the risk desk's rules from plain English, evaluates them, and answers every event synchronously.

## Current implementation

The API implements validation, per-night sequencing and gap timeouts, idempotency,
all 49 history features, built-in facts, strict rule evaluation, the ledger,
holds/verdicts, internal transfers, capacity, freezing, and live Gemini compilation.
The compiler also supports OpenAI-compatible providers through an optional base URL.
The official Night 0 fixture is included, along with three custom nights.

Rule combination defaults to severity order (DECLINE > HOLD > APPROVE), with unique
non-NONE reasons in evaluation order. These two policies are isolated in
`app/engine/combine.py` because the published specification does not explicitly
state the combination policy for multiple non-stopping matches.
A failed compilation returns 422, consumes its sequence, and preserves the
previous rules (or the initial default after a failed start).

Quick start from this directory on Windows (Python 3.12+):

```powershell
Copy-Item .env.example .env   # only if .env does not already exist
# Fill in LLM_MODEL and LLM_API_KEY in .env, then:
.\.venv\Scripts\python.exe -m app
# In another terminal:
.\.venv\Scripts\python.exe -m pytest -v
.\.venv\Scripts\python.exe scripts/compile_check.py tests/paraphrases.json --interval 5
.\.venv\Scripts\python.exe scripts/verify.py --url http://127.0.0.1:8000
```

`python -m app` loads `.env` and honors `PORT`, always with one worker.
Health checks and empty rulesets require no LLM credentials. Keep `.env` out of Git.
Set `LLM_PROVIDER=gemini`, your exact `LLM_MODEL`, and `LLM_API_KEY` locally and in
Render. Gemini uses its official OpenAI-compatible endpoint and minimal reasoning
on newer Flash-Lite models (low on other Gemini models); `LLM_REASONING_EFFORT`
overrides that. `LLM_BASE_URL` is optional.
See `DEPLOYMENT.md` for hosting and final verification commands.

## Endpoints

| Method | Path | Response |
|---|---|---|
| `GET` | `/health` | `200 {"status": "ok"}` |
| `POST` | `/decide` | One event in, one decision out (`200`), or an error (`400` / `409` / `422`) |

Example response for a money-out event:

```json
{
  "decision": "HOLD",
  "reason_codes": ["ACCOUNT_TAKEOVER"],
  "matched_rules": ["R-ATO-03"],
  "actions": [],
  "balance_after": 65000,
  "facts": {"f.mins_since_sim_swap": 15, "counterparty.is_new": true,
            "f.out_count_10m": 0, "f.failed_logins_45m": 2},
  "explanation": "HOLD by R-ATO-03 (ACCOUNT_TAKEOVER); facts: ..."
}
```

Non-money events always get:

```json
{"decision": "ACK", "reason_codes": ["NONE"], "matched_rules": [], "actions": []}
```

## How it works

```
POST /decide
  └─ validation   raw JSON → 400 MALFORMED_JSON / MISSING_FIELD / INVALID_FIELD /
  │               UNKNOWN_TYPE / UNKNOWN_SESSION / UNKNOWN_ACCOUNT
  └─ sequencer    per-night lock, reorders by seq, gap timeout, idempotent replays,
  │               409 PAYLOAD_MISMATCH / STALE_SEQ
  └─ pipeline     money in → credit
  │               money out → frozen? → funds? → rule engine → hold capacity → freeze → apply
  └─ rule engine  compiled AST, strict JSON typing, priority/id order, stop flags
       ├─ facts      8 built-in facts + 49 table-driven features over the night's history
       └─ compiler   English rule → LLM → AST (feature descriptors resolved in code) → cached
```

Key design choices:

- **Single process, single worker, in-memory state.** Each night has its own `asyncio.Lock`; nights never share state.
- **Raw-body validation.** FastAPI's automatic 422 is bypassed; 422 is reserved for `COMPILATION_FAILED`.
- **LLM compiler with descriptors.** The model describes *what a feature counts* (types, key, window, filter, whether the current event counts); code maps that description to the exact keyword. Anything undefined becomes a missing fact, as the rule language requires.
- **Compile cache.** Rules are cached by `sha256(text)`, so the same text always compiles identically across nights and duplicates.
- **Table-driven features.** Every feature is one config row computed by one generic function.

Full design, the feature table and the list of edge cases are in [`BUILD_PLAN.md`](BUILD_PLAN.md).

## Repository layout

```text
app/
  main.py  config.py  errors.py  validation.py  session.py
  sequencer.py  pipeline.py  explain.py
  engine/    ast.py  evaluator.py  combine.py
  facts/     history.py  features.py  builtins.py
  compiler/  catalogue.py  prompt.py  llm.py  resolve.py  check.py  cache.py
scripts/     replay.py  compile_check.py
nights/      night0.json  custom_*.json
tests/       test_evaluator.py  test_features.py  test_paraphrases.py
```

## Running locally

Requires Python 3.12+.

```bash
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env               # then fill in the LLM settings

uvicorn app.main:app --host 0.0.0.0 --port 8000 --workers 1
```

### Environment variables

| Variable | Purpose | Example |
|---|---|---|
| `PORT` | Port to listen on (set by most hosts) | `8000` |
| `LLM_PROVIDER` | Which LLM API the compiler calls | `gemini` |
| `LLM_MODEL` | Model name | – |
| `LLM_API_KEY` | API key for the compiler | – |
| `COMPILE_TIMEOUT_S` | Max time to compile one ruleset; at most 7 s | `7` |
| `LLM_BASE_URL` | Optional OpenAI-compatible API base override | Leave blank for Gemini |
| `LLM_REASONING_EFFORT` | Optional model-specific reasoning override | Leave blank for the tested default |

## Testing

```bash
# unit tests
pytest -v

# replay a night file and diff every graded field (explanation is ignored)
python scripts/replay.py nights/night0.json --url http://localhost:8000

# same, against the deployed service
python scripts/replay.py nights/night0.json --url https://<your-service>

# compile rule texts and print the ASTs
python scripts/compile_check.py tests/paraphrases.json
```

`replay.py` sends deliveries in the file's order, fires out-of-order waves concurrently, and compares status, `decision`, `reason_codes`, `matched_rules`, `actions`, `balance_after` and every value in `facts`.

## Deployment

Deploy directly as a Python app on any host that runs a build and a start command.

- **Build command:** `pip install -r requirements.txt`
- **Start command:** `uvicorn app.main:app --host 0.0.0.0 --port $PORT --workers 1`
- **Python version:** 3.12+, set in the host's settings or its version file.
- **Environment:** the LLM variables from the table above.

Deployment requirements:

- **Exactly one worker.** All state is in memory.
- **No sleeping or restarts** during the 48-hour evaluation window (until 12 Dec 2026, 22:00 BST). A restart loses nights in progress.
- **Public HTTPS URL.** `/health` must answer within 90 s of the grader's first call.

## Notes

- All customers, accounts and events are synthetic; Byte City Bank is fictional.
- `memo` text is treated as data only, never as instructions, including when it reaches the LLM.
