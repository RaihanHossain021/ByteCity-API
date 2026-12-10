# Replay fixtures

`night0.json` is the official Night 0 fixture. The replay tool accepts its
status/body fields and wave metadata, including delivery order `[4, 3]`.

`health_smoke.json` checks health and the missing-field error response.
`custom_ledger.json` checks internal credits, money in, and insufficient funds.
`custom_capacity.json` checks reservations, release, capacity, updates, and duplicates.
`custom_ordering.json` checks out-of-order waves, gaps, stale events, and 400/409 errors.

Local fixtures contain `{"deliveries": [...]}`. Each delivery contains an `event`
object and `expected: {"status": 200, "body": {...}}`. POST `/decide` is the default.
For health checks, specify `"method": "GET", "path": "/health"` and omit `event`.
A nested list of deliveries is one concurrent wave; waves run sequentially.
Use waves for out-of-order events so waiting for an earlier sequence cannot block
the client from delivering it. Comparison checks status and all graded fields,
including exact facts and JSON types, and ignores explanation text.

Run from the repository root:

```powershell
.\.venv\Scripts\python.exe scripts/replay.py nights/health_smoke.json --url http://127.0.0.1:8000
.\.venv\Scripts\python.exe scripts/verify.py --url http://127.0.0.1:8000
```
