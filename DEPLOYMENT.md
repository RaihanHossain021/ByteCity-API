# Render deployment and verification

## Current verification status

- Local: 136 tests passed; `pip check` found no broken requirements.
- Live Night 0 and all three custom nights: zero differences in the latest run.
- Live bursts: both sets of 3 nights x 30 requests had zero accounting/response differences.
- Latest live latency: p99 1.035 s with new connections and 1.754 s with reused connections.
  These are within the 8-second deadline but miss the plan's sub-second target.
- The latest uncached-rule check passed 2 of 3 starts; one returned 422. An earlier
  run passed all three after the seven-second budget change. Gemini timeouts and
  503s remain an intermittent availability limitation. Do not describe deployment
  acceptance as consistently green until uncached compilation is reliable.
- A complete 14-case live compiler run passed before the latency follow-up; a later
  run with the compact prompt had 13 passes and one provider 503. The unit tests
  do not substitute for this provider availability check.

`RECORDING_GUIDE.txt` contains the requested timed narration and recording/submission
procedure. Recording and submission are handled by the user.

Use the GitHub repository root, branch `main`, and Python 3.14.6 (the tested local version).

| Setting | Value |
|---|---|
| Build | `pip install -r requirements.txt` |
| Start | `python -m app` |
| Health check | `/health` |
| Instances | One |
| Workers | One (set by the startup command) |
| `LLM_PROVIDER` | `gemini` |
| `LLM_MODEL` | `gemini-3.5-flash-lite` (or your tested model) |
| `LLM_API_KEY` | Your Gemini key, entered only in Render Environment |
| `COMPILE_TIMEOUT_S` | `7` (one second below the HTTP deadline) |

Render supplies `PORT`. The app binds `0.0.0.0` and uses that port. A health check
does not prove LLM credentials or quota work: verify a complete night too.
Do not commit `.env` or upload it as a repository file. Keep `.env.example` tracked.

From a local terminal in the repository directory:

```powershell
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe scripts/compile_check.py tests/paraphrases.json --interval 5
.\.venv\Scripts\python.exe scripts/verify.py --url https://bytecity-api.onrender.com --cold-compiler
```

The verifier creates fresh synthetic session IDs, replays Night 0 and three custom
nights, then checks balances, decisions, and duplicate behavior during a burst of
three nights with 30 requests each. It repeats the burst with fresh nights and
reused HTTP connections, reporting both latency distributions. It prints diffs
and exits nonzero on failure. `--cold-compiler` additionally checks three uncached
rule texts and their approval/decline boundaries.
Compiler comparison accepts equivalent grouping and constant-false empty lists;
it checks exact fact names, operators, typed literals, outcomes, and stop flags.

Compilation is asynchronous and cached by text hash. Slow or invalid translations
may use one additional request, within the same seven-second total budget. Confirm
your Gemini request/token quota can handle concurrent nights; 429s and timeouts
produce a stored 422 and preserve the previous ruleset. The diagnostics interval
spaces the test calls only; it does not slow banking requests or extend their budget.

All banking state is in memory. Restarts, redeploys, and idle shutdown lose live
nights. For the evaluation window, use a service that stays running, keep exactly
one instance/worker, and turn off automatic deploys once the final code is ready.
A paid service still needs monitoring because it can restart. Do not redeploy or
commit after the contest's submission lock.

Final submission requires the public base URL (without `/health`), repository URL,
and a recorded explanation video. No submission form or video destination was
provided in this workspace; these are separate from API verification.
