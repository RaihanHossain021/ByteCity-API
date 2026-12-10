"""Official replay with the published reference translations injected, not a live LLM."""
from copy import deepcopy
import json
from pathlib import Path

import httpx

from app.compiler.cache import Compiler
from app.main import create_app
from scripts.replay import replay, normalize_fixture


async def test_official_night_with_published_asts(night0):
    cases=json.loads(Path("tests/paraphrases.json").read_text(encoding="utf-8"))[:3]
    translations={case["text"]:case["expected"] for case in cases}
    async def reference_translate(text):
        return deepcopy(translations[text])
    app=create_app(compiler=Compiler(reference_translate))
    async with app.router.lifespan_context(app), httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url="http://test") as client:
        count, failures=await replay(night0,client)
        assert (count,failures) == (7,[])
        state=app.state.sessions["S-014"]
        assert [e["seq"] for e in state.history.events] == list(range(1,8))
        assert state.accounts["A-113"].balance == 65000
        assert state.processed[6][1][1]["decision"] == "HOLD"


def test_official_wave_order(night0):
    normalized=normalize_fixture(night0)
    assert [d["event"]["seq"] for d in normalized["deliveries"][2]] == [4,3]
