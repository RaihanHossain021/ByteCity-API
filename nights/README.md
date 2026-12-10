# Replay fixtures

The official `Night_Watch_Night_0.json` was not supplied. Place it here as
`night0.json` when available. Its format must be checked before adding an adapter;
the local replay format below does not claim compatibility with that file.

`health_smoke.json` exercises the Phase 0 server, including its temporary 501.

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
```
