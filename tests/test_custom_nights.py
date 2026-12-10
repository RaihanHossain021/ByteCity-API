import json
from pathlib import Path

import httpx
import pytest

from app.main import create_app
from scripts.replay import replay


@pytest.mark.parametrize("path", sorted(Path("nights").glob("custom_*.json")),ids=lambda p:p.stem)
async def test_custom_night(path):
    app=create_app()
    async with app.router.lifespan_context(app), httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url="http://test") as client:
        data=json.loads(path.read_text(encoding="utf-8"))
        count,failures=await replay(data,client)
        assert not failures, failures
        assert count >= 9
