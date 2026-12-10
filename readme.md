# Night Watch — Real-Time Fraud Rule Engine

Byte City Bank's real-time rule engine for the **RUET CSE Fest 2K27 Byte City AI Hackathon (Mission 01: Night Watch)**.

The service receives every event of a simulated banking night, puts the events back in order, keeps each account's ledger, compiles the risk desk's rules from plain English, evaluates them, and answers every event synchronously.

## Current implementation: Phase 0

The next implementation layer is now available as independently tested components:
strict event validation, night state, ordering/idempotency/gap handling, all 49
history features, built-ins, the evaluator, descriptor resolution, AST checks,
compile cache, and asynchronous Gemini/OpenAI-compatible compilation. The official
Night 0 fixture is included in `nights/night0.json`. HTTP pipeline integration is next.
Compiler transport tests use a mock provider; live translation requires configured
`LLM_PROVIDER`, `LLM_MODEL`, and `LLM_API_KEY`.

The repository structure, typed rule interfaces, environment configuration,
`GET /health`, error envelope, and local replay scaffold are implemented.
`POST /decide` rejects malformed JSON with 400 and returns
`501 {"error": "NOT_IMPLEMENTED"}` for JSON objects until Phase 1/2 is wired.
The remaining module files mark their planned phases; the functionality described
below is the target architecture, not a completed fraud engine.

The official Night 0 fixture and rule-language specification are not included.
See `nights/README.md` for the local replay format and that limitation.

Quick start from this directory on Windows (Python 3.12+):

```powershell
.\.venv\Scripts\python.exe -m app
# In another terminal:
.\.venv\Scripts\python.exe -m pytest -v
.\.venv\Scripts\python.exe scripts/replay.py nights/health_smoke.json --url http://127.0.0.1:8000
```

Optionally copy `.env.example` to `.env`. `python -m app` loads it and honors
`PORT`, always with one worker. Health checks require no LLM credentials.
For hosting, use build command `pip install -r requirements.txt` and start command
`python -m app`. Public deployment requires a hosting target and has not yet been performed.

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
| `LLM_PROVIDER` | Which LLM API the compiler calls | `openai` |
| `LLM_MODEL` | Model name | – |
| `LLM_API_KEY` | API key for the compiler | – |
| `COMPILE_TIMEOUT_S` | Max time to compile one ruleset | `6` |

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
