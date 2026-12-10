import asyncio
import json
from pathlib import Path

import httpx
import pytest

from app.main import create_app
from scripts.replay import replay


async def test_smoke_fixture_against_app():
    data = json.loads(Path("nights/health_smoke.json").read_text())
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=create_app()), base_url="http://test") as client:
        assert await replay(data, client) == (2, [])


async def test_wave_is_concurrent_and_next_wave_waits():
    arrivals = []
    both = asyncio.Event()

    async def handler(request):
        seq = json.loads(request.content)["seq"]
        arrivals.append(seq)
        if len(arrivals) == 2:
            both.set()
        if seq in (4, 3):
            await asyncio.wait_for(both.wait(), 1)
        else:
            assert arrivals[:2] == [4, 3]
        return httpx.Response(200, json={"decision": "ACK", "explanation": "ignored"})

    def delivery(seq):
        return {"event": {"seq": seq}, "expected": {"status": 200, "body": {"decision": "ACK"}}}

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler), base_url="http://test") as client:
        assert await replay({"deliveries": [[delivery(4), delivery(3)], delivery(5)]}, client) == (3, [])


async def test_status_facts_types_and_unexpected_graded_fields_are_checked():
    async def handler(request):
        return httpx.Response(409, json={"facts": {"count": True}, "actions": [], "explanation": "ignored"})

    data = {"deliveries": [{"event": {}, "expected": {"status": 200, "body": {"facts": {"count": 1}}}}]}
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler), base_url="http://test") as client:
        count, failures = await replay(data, client)
    assert count == 1
    assert len(failures) == 2


async def test_fixture_is_fully_validated_before_network():
    def handler(request):
        pytest.fail("Invalid fixtures must not send any requests")

    data = {"deliveries": [{"event": {}, "expected": {"status": 200, "body": {"decision": "ACK"}}}, {}]}
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler), base_url="http://test") as client:
        with pytest.raises(ValueError):
            await replay(data, client)


async def test_connection_error_is_reported():
    def handler(request):
        raise httpx.ConnectError("offline", request=request)

    data = {"deliveries": [{"event": {}, "expected": {"status": 200, "body": {"decision": "ACK"}}}]}
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler), base_url="http://test") as client:
        count, failures = await replay(data, client)
    assert count == 1
    assert "request failed" in failures[0]
