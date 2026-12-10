import json
from pathlib import Path

import httpx
import pytest

from app.main import create_app
from scripts.replay import replay
from app.validation import validate


@pytest.mark.parametrize("path", sorted(Path("nights").glob("custom_*.json")),ids=lambda p:p.stem)
async def test_custom_night(path):
    app=create_app()
    async with app.router.lifespan_context(app), httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url="http://test") as client:
        data=json.loads(path.read_text(encoding="utf-8"))
        count,failures=await replay(data,client)
        assert not failures, failures
        assert count >= 9


@pytest.mark.parametrize("path", sorted(Path("nights").glob("custom_*.json")),ids=lambda p:p.stem)
def test_custom_fixture_timestamps_and_schema(path):
    data=json.loads(path.read_text(encoding="utf-8"))
    unique={}
    for item in data["deliveries"]:
        for delivery in item if isinstance(item,list) else [item]:
            if delivery["expected"]["status"] == 400:
                continue
            event=delivery["event"]
            validate(event)
            unique.setdefault(event["seq"],event)
    ordered=[unique[seq] for seq in sorted(unique)]
    assert ordered[0]["type"] == "SESSION_START"
    assert ordered[-1]["type"] == "SESSION_END"
    assert all(a["ts"] < b["ts"] for a,b in zip(ordered,ordered[1:]))
