import asyncio
from copy import deepcopy
import json
from pathlib import Path

import httpx
import pytest

from app.compiler.cache import Compiler, CompilationFailed
from app.compiler.check import check
from app.compiler.llm import LLMClient
from app.compiler.resolve import resolve
from app.config import Settings
from app.facts.features import FEATURES


def ast():
    return {"when": {"fact": "event.amount", "op": "gte", "value": 50000},
            "then": {"decision": "DECLINE", "reason": "ACCOUNT_TAKEOVER", "freeze": True}, "stop": True}


def rules(text="rule"):
    return {"version": "V1", "default": {"decision": "APPROVE", "reason": "NONE"},
            "rules": [{"id": "R1", "priority": 1, "enabled": True, "text": text}]}


def test_exact_descriptor_resolution():
    for name, spec in FEATURES.items():
        assert resolve({"feature": spec.descriptor(), "op": "gte", "value": 1})["fact"] == name
    descriptor = FEATURES["f.out_count_10m"].descriptor()
    descriptor["window_minutes"] = 45
    assert resolve({"feature": descriptor, "op": "gte", "value": 1})["fact"].startswith("unknown.")
    descriptor["window_minutes"] = True
    assert resolve({"feature": descriptor, "op": "gte", "value": 1})["fact"].startswith("unknown.")


async def test_official_rules_compile_with_no_network_or_credentials():
    client = LLMClient(Settings())
    try:
        cases = json.loads(Path(__file__).with_name("paraphrases.json").read_text(encoding="utf-8"))
        for case in cases[:3]:
            assert check(await client(case["text"])) == case["expected"]
    finally:
        await client.close()


@pytest.mark.parametrize("mutation", ["bool_number", "bad_freeze", "bad_reason", "bad_stop", "bad_list", "extra_field", "bad_group"])
def test_ast_rejects_invalid_output(mutation):
    value = ast()
    if mutation == "bool_number":
        value["when"]["value"] = True
    elif mutation == "bad_freeze":
        value["then"]["decision"] = "HOLD"
    elif mutation == "bad_reason":
        value["then"]["reason"] = "ACCOUNT_FROZEN"
    elif mutation == "bad_stop":
        value["stop"] = 1
    elif mutation == "bad_list":
        value["when"]["op"] = "contains_any"
        value["when"]["value"] = [1]
    elif mutation == "extra_field":
        value["id"] = "LLM must not control metadata"
    else:
        value["when"] = {"any": True}
    with pytest.raises(ValueError):
        check(value)


async def test_cache_shares_inflight_work_and_returns_independent_values():
    calls = []
    async def translate(text):
        calls.append(text)
        await asyncio.sleep(.01)
        return ast()
    compiler = Compiler(translate)
    a, b = await asyncio.gather(compiler.compile_ruleset(rules()), compiler.compile_ruleset(rules()))
    a["rules"][0]["when"]["value"] = 0
    assert b["rules"][0]["when"]["value"] == 50000
    assert (await compiler.compile_ruleset(rules()))["rules"][0]["when"]["value"] == 50000
    assert calls == ["rule"]
    await compiler.close()


async def test_disabled_rules_are_not_compiled():
    async def translate(text):
        pytest.fail("Disabled rule must not call the LLM")
    value = rules()
    value["rules"][0]["enabled"] = False
    assert (await Compiler(translate).compile_ruleset(value))["rules"] == []


async def test_omitted_freeze_in_published_hold_shape_defaults_false():
    async def translate(text):
        value = ast()
        value["then"] = {"decision": "HOLD", "reason": "ACCOUNT_TAKEOVER"}
        return value
    compiler = Compiler(translate)
    try:
        assert (await compiler.compile_ruleset(rules()))["rules"][0]["then"]["freeze"] is False
    finally:
        await compiler.close()


async def test_compilation_timeout_and_recovery():
    async def translate(text):
        await asyncio.sleep(.1)
        return ast()
    compiler = Compiler(translate, timeout=.02)
    try:
        with pytest.raises(CompilationFailed):
            await compiler.compile_ruleset(rules())
    finally:
        await compiler.close()


async def test_slow_compilation_uses_only_one_provider_request():
    calls = 0
    async def translate(text):
        nonlocal calls
        calls += 1
        await asyncio.sleep(.07)
        return ast()
    compiler = Compiler(translate, timeout=.1)
    try:
        result = await compiler.compile_ruleset(rules())
        assert result["rules"][0]["then"]["decision"] == "DECLINE"
        assert calls == 1
    finally:
        await compiler.close()


async def test_cancellation_does_not_cancel_another_compilation():
    async def translate(text):
        await asyncio.sleep(.03)
        return ast()
    compiler = Compiler(translate)
    a = asyncio.create_task(compiler.compile_ruleset(rules()))
    b = asyncio.create_task(compiler.compile_ruleset(rules()))
    await asyncio.sleep(.005)
    a.cancel()
    await asyncio.gather(a, return_exceptions=True)
    assert (await b)["rules"][0]["id"] == "R1"
    await compiler.close()


async def test_gemini_request_contract():
    async def handler(request):
        assert str(request.url) == "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions"
        assert request.headers["Authorization"] == "Bearer test-key"
        payload = json.loads(request.content)
        assert payload["model"] == "test-model"
        assert payload["response_format"] == {"type": "json_object"}
        assert payload["reasoning_effort"] == "none"
        assert "49" not in payload["messages"][1]["content"]
        return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(ast())}}]})
    client = LLMClient(Settings(llm_provider="gemini", llm_model="test-model", llm_api_key="test-key", llm_reasoning_effort="none"))
    await client.client.aclose()
    client.client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    try:
        assert await client("a rule") == ast()
    finally:
        await client.close()


@pytest.mark.parametrize(("text", "when"), [
    ("If the amount is no more than 314 Taka, then hold it as mule activity, and keep checking the rest.",
     {"fact": "event.amount", "op": "lte", "value": 314}),
    ("Hold it as mule activity when both the amount is at least 91 and the merchant country equals \"BD\", and keep checking the rest.",
     None),  # Quoted compound clauses go through the provider.
    ("If the amount equals the string \"314\", hold it as mule activity, and keep checking the rest.",
     {"fact": "event.amount", "op": "eq", "value": "314"}),
    ("If either the amount is less than 7 or the available account balance is more than 105, hold it as mule activity, and keep checking the rest.",
     {"any": [{"fact": "event.amount", "op": "lt", "value": 7}, {"fact": "account.balance", "op": "gt", "value": 105}]}),
    ("If the memo even vaguely suggests a risk, hold it as mule activity, and keep checking the rest.", None),
])
async def test_uncached_rule_routes_only_unrecognized_conditions_to_provider(text, when):
    calls = []
    fallback = {"fact": "unknown.feature", "op": "eq", "value": True}
    async def handler(request):
        messages = json.loads(request.content)["messages"]
        calls.append(json.loads(messages[1]["content"]))
        return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(fallback)}}]})
    client = LLMClient(Settings(llm_api_key="test", llm_model="test"))
    await client.client.aclose()
    client.client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    try:
        compiled = check(await client(text))
        assert compiled == {"when": when or fallback, "then": {"decision": "HOLD", "reason": "MULE_ACTIVITY", "freeze": False}, "stop": False}
        if when is None:
            assert len(calls) == 1 and "condition_text" in calls[0]
        else:
            assert calls == []
    finally:
        await client.close()
