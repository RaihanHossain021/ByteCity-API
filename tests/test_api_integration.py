import asyncio
from copy import deepcopy
from datetime import datetime, timedelta

import httpx
import pytest

from app.compiler.cache import Compiler
from app.main import create_app


def at(template, seq, **fields):
    event=deepcopy(template)
    ts=(datetime.fromisoformat(template["ts"])+timedelta(seconds=seq)).isoformat()
    event.update(seq=seq,ts=ts,received_at=ts,**fields)
    return event


async def test_concurrent_withdrawals_duplicates_and_isolation(start,transfer):
    app=create_app()
    async with app.router.lifespan_context(app), httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url="http://test") as client:
        for sid in ("one","two","three"):
            assert (await client.post("/decide",json=dict(start,session_id=sid))).status_code == 200
        events=[dict(at(transfer,n,amount=10000),session_id=sid) for sid in ("one","two","three") for n in range(2,32)]
        results=await asyncio.gather(*(client.post("/decide",json=e) for e in events))
        assert all(r.status_code == 200 for r in results)
        assert sum(r.json()["decision"] == "APPROVE" for r in results) == 24
        assert all(s.accounts["A-113"].balance == 0 for s in app.state.sessions.values())
        duplicate=await client.post("/decide",json=events[0])
        assert duplicate.json() == results[0].json()
        mismatch=await client.post("/decide",json=dict(events[0],amount=999))
        assert mismatch.status_code == 409 and mismatch.json()["error"] == "PAYLOAD_MISMATCH"


async def test_bad_event_does_not_consume_sequence_or_mutate_state(start,transfer):
    app=create_app()
    async with app.router.lifespan_context(app), httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url="http://test") as client:
        unknown=await client.post("/decide",json=transfer)
        assert unknown.json() == {"error":"UNKNOWN_SESSION"}
        await client.post("/decide",json=start)
        event=at(transfer,2)
        bad=await client.post("/decide",json=dict(event,account_id="unknown"))
        assert bad.json() == {"error":"UNKNOWN_ACCOUNT"}
        state=app.state.sessions[start["session_id"]]
        assert state.sequencer.next_seq == 2 and len(state.history.events) == 1
        assert (await client.post("/decide",json=event)).json()["balance_after"] == 65000


async def test_failed_start_uses_default_and_duplicate_replays_422(start,transfer):
    async def fail(text):
        raise ValueError("unavailable")
    start["config"]["rules"]["rules"]=[{"id":"bad","priority":1,"enabled":True,"text":"bad"}]
    start["config"]["rules"]["default"]={"decision":"HOLD","reason":"NONE"}
    app=create_app(compiler=Compiler(fail))
    async with app.router.lifespan_context(app), httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url="http://test") as client:
        for _ in range(2):
            result=await client.post("/decide",json=start)
            assert result.status_code == 422 and result.json() == {"error":"COMPILATION_FAILED"}
        body=(await client.post("/decide",json=at(transfer,2))).json()
        assert body["decision"] == "HOLD" and body["balance_after"] == 65000
