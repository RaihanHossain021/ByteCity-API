import re

import httpx
import pytest

from app.compiler.cache import Compiler
from app.main import create_app
from scripts.verify import cold_compile


@pytest.mark.parametrize("broken",[False,True])
async def test_cold_verifier_checks_compilation_and_boundary_decisions(broken):
    calls=[]
    async def translate(text):
        calls.append(text)
        threshold=int(re.search(r"\d+",text).group())
        return {"when":{"fact":"event.amount","op":"gt" if "more than" in text else "gte","value":threshold},
                "then":{"decision":"APPROVE" if broken else "DECLINE","reason":"CARD_TESTING","freeze":False},"stop":True}
    app=create_app(compiler=Compiler(translate))
    async with app.router.lifespan_context(app),httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url="http://test") as client:
        failures=await cold_compile(client,"test-cold")
    assert len(calls) == 3
    assert len(failures) == (3 if broken else 0)
