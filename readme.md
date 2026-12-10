# Night Watch

Real-time fraud rule engine for **Mission 01 · Byte City AI Hackathon · RUET CSE Fest 2K27**.

Night Watch receives the events of a simulated banking night, restores their sequence, maintains account balances, and evaluates fraud rules written in plain English.

## Check the deployed API

| Resource | Address |
| --- | --- |
| Base URL | https://bytecity-api.onrender.com |
| Health check | [GET /health](https://bytecity-api.onrender.com/health) |
| Interactive documentation | [GET /docs](https://bytecity-api.onrender.com/docs) |
| Event submission | `POST https://bytecity-api.onrender.com/decide` |

> **Opening the base URL returns HTTP 404 with `{"detail":"Not Found"}`.** The service exposes API endpoints. Use `/health` to check availability.

### Judge verification

1. Open the health check. Expect HTTP **200** and `{"status":"ok"}`.
2. Review the interactive documentation for the available endpoints.
3. Send events as JSON to `POST /decide`, beginning with a valid `SESSION_START`. Its `config.rules` supplies the initial English ruleset.

Opening `/decide` in a browser sends GET and returns HTTP 405. The endpoint reads raw JSON, so Swagger has no event-body form. Use the included replay tool or another HTTP client.

With Python and the project dependencies installed, replay the official practice night.

```bash
python scripts/replay.py nights/night0.json --url https://bytecity-api.onrender.com
```

Run the broader verification suite for official and custom nights, fresh rules, boundary decisions, and concurrent balance checks.

```bash
python scripts/verify.py --url https://bytecity-api.onrender.com --cold-compiler
```

The verifier creates fresh session IDs and exits with a nonzero code if it finds differences.

### Verification status and limitations

| Check | Latest observed result |
| --- | --- |
| Automated tests | 142 passed |
| Rule paraphrase cases | 14 passed |
| Deployed fresh-rule checks | Four passed, including Gemini fallback |
| Official and custom replays | Passed |
| Concurrent ledger checks | Passed |
| End-to-end burst p99 | 1.155 s with new connections, 1.524 s with reused connections |
| One-second p99 target | Unmet on the current free Render service in Oregon |

Latency figures are observations from a test run and vary with network and hosting conditions. The deployed checks completed within the eight-second request deadline.

Recognized wording compiles locally on first use. Other wording requires Gemini. If compilation exceeds its seven-second budget, the ruleset returns HTTP 422. A healthy `/health` response confirms service availability independently of Gemini.

## Features

- Strict event validation with explicit error responses.
- Per-night sequencing, gap timeouts, and idempotent duplicate replay.
- Eight built-in facts and all 49 published history features.
- English-rule compilation, validated rule trees, and shared compilation caching.
- Rule evaluation with strict JSON types, priorities, and stop flags.
- Account balances, holds, analyst verdicts, internal transfers, capacity limits, and freezing.

The repository includes the official Night 0 fixture and three custom nights covering capacity, ledger behavior, and ordering.

## Local setup

Requires **Python 3.12 or later**. Run commands from the repository directory.

### Windows PowerShell

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env
```

If a local `.env` already exists, keep its configured values. Edit `.env` to set `LLM_PROVIDER`, `LLM_MODEL`, and `LLM_API_KEY`, then start the service.

```powershell
.\.venv\Scripts\python.exe -m app
```

### macOS and Linux

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
cp .env.example .env
# Set the LLM values in .env before starting.
python -m app
```

Open http://127.0.0.1:8000/health or http://127.0.0.1:8000/docs. The startup command loads `.env`, honors `PORT`, and runs one worker.

### Configuration

| Variable | Purpose | Default or guidance |
| --- | --- | --- |
| `PORT` | HTTP listening port | `8000` |
| `LLM_PROVIDER` | Compilation provider | Set to `gemini` for Gemini |
| `LLM_MODEL` | Provider model identifier | Set your exact model name |
| `LLM_API_KEY` | Provider API key | Store in local or hosting environment |
| `COMPILE_TIMEOUT_S` | Total ruleset compilation budget | `7`, maximum seven seconds |
| `LLM_BASE_URL` | Optional OpenAI-compatible API base | Leave blank for the standard provider endpoint |
| `LLM_REASONING_EFFORT` | Optional reasoning override | Leave blank for the model-dependent default |

Gemini uses its official OpenAI-compatible endpoint. The default reasoning effort is minimal for newer Flash-Lite models and low for other Gemini models.

Health checks and empty rulesets require no LLM credentials. Keep `.env` out of Git. The committed `.env.example` provides the configuration template.

## API reference

| Method | Path | Result |
| --- | --- | --- |
| GET | `/health` | HTTP 200 with `{"status":"ok"}` |
| GET | `/docs` | Interactive API documentation |
| POST | `/decide` | Event response or HTTP 400, 409, or 422 |

### Money-out response

```json
{
  "decision": "HOLD",
  "reason_codes": ["ACCOUNT_TAKEOVER"],
  "matched_rules": ["R-ATO-03"],
  "actions": [],
  "balance_after": 65000,
  "facts": {
    "f.mins_since_sim_swap": 15,
    "counterparty.is_new": true,
    "f.out_count_10m": 0,
    "f.failed_logins_45m": 2
  },
  "explanation": "HOLD by R-ATO-03 (ACCOUNT_TAKEOVER)"
}
```

### Acknowledgement

Successfully processed non-money events receive an acknowledgement.

```json
{
  "decision": "ACK",
  "reason_codes": ["NONE"],
  "matched_rules": [],
  "actions": []
}
```

### Errors

| Status | Meaning |
| --- | --- |
| 400 | Malformed JSON, invalid fields, or invalid event/session/account references |
| 409 | Duplicate payload mismatch or stale sequence |
| 422 | Rule compilation failed |

Failed compilation consumes the event sequence and preserves the previous rules. A failed session start retains the initial default.

## Processing model

```text
POST /decide
  → Validate the event
  → Sequence within its night and replay duplicates
  → Compile rules on session start or rules update
  → Read event facts and night history
  → Evaluate rules and apply ledger actions
  → Store the event and response
```

### Design decisions

| Area | Behavior |
| --- | --- |
| State | One process and one worker, with in-memory state isolated by night |
| Concurrency | An asyncio lock serializes each night's processing |
| Compilation | Recognized complete clauses compile locally, with Gemini handling other wording |
| Cache | Successful compilations are shared by the SHA-256 hash of the rule text |
| History features | A common computation engine reads the published feature registry |
| Rule combination | Severity order is DECLINE, HOLD, APPROVE, with unique non-NONE reasons in evaluation order |
| Validation | Raw-body validation reserves HTTP 422 for compilation failures |

The published specification leaves the combination policy for multiple non-stopping matches unspecified. The selected severity and reason policies are isolated in `app/engine/combine.py`.

## Tests and verification

Run the automated suite from an environment with dependencies installed.

```bash
python -m pytest -q
```

With the local server running, replay the official fixture and run full verification.

```bash
python scripts/replay.py nights/night0.json --url http://127.0.0.1:8000
python scripts/verify.py --url http://127.0.0.1:8000 --cold-compiler
```

Check compiler output against the paraphrase cases using the configured provider.

```bash
python scripts/compile_check.py tests/paraphrases.json --interval 5
```

The replay tool sends deliveries in fixture order, submits out-of-order waves concurrently, and compares HTTP status and graded response fields, including every fact value. Explanatory prose is excluded from comparison.

## Repository structure

```text
app/
  main.py             HTTP entry points
  config.py           Environment settings
  validation.py       Event validation
  sequencer.py        Ordering and duplicate replay
  session.py          Night and account state
  pipeline.py         Event processing and ledger actions
  explain.py          Decision explanations
  compiler/           Spoken parser, Gemini client, validation, and cache
  engine/             Rule trees, evaluation, and result combination
  facts/              History, built-in facts, and feature registry
scripts/
  replay.py           Fixture replay and response comparison
  verify.py           Deployed and local acceptance checks
  compile_check.py    Rule translation checks
nights/               Official and custom replay fixtures
tests/                Automated regression suite
.env.example          Configuration template
requirements.txt      Python dependencies
```

## Hosting

The current deployment uses **Render Free in Oregon (US West)**.

| Setting | Value |
| --- | --- |
| Build command | `pip install -r requirements.txt` |
| Start command | `python -m app` |
| Health check path | `/health` |
| Worker count | One |
| Configuration | Set LLM variables in the host environment |

State resides in process memory. A restart clears active nights, and multiple workers would create independent copies of state. Evaluation requires a publicly accessible HTTPS endpoint and availability throughout the evaluation window.

## Data and secrets

Customers, accounts, and events are synthetic. Byte City Bank is fictional.

Memo text and quoted literals are treated as input data during compilation. API keys belong in ignored local environment files or hosting environment settings.
