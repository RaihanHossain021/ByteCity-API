"""Async JSON compilation through OpenAI-compatible OpenAI or Gemini endpoints."""
import json
import httpx
from app.compiler.prompt import system_prompt
from app.compiler.spoken import local_condition, split_rule

GEMINI_BASE_URL = "https://generativelanguage.googleapis.com/v1beta/openai/"

class LLMClient:
    def __init__(self, settings):
        self.settings = settings
        self.client = httpx.AsyncClient(timeout=settings.compile_timeout_s, limits=httpx.Limits(keepalive_expiry=60))

    async def __call__(self, text):
        parts = split_rule(text)
        if parts:
            words, outcome, stop = parts
            condition = local_condition(words)
            if condition is None:
                condition = await self._request("condition_text", words)
            return {"when": condition, "then": outcome, "stop": stop}
        return await self._request("rule_text", text)

    async def _request(self, field, text):
        settings = self.settings
        if not settings.llm_api_key or not settings.llm_model:
            raise ValueError("LLM_MODEL and LLM_API_KEY must be configured")
        base = settings.llm_base_url or (GEMINI_BASE_URL if settings.llm_provider == "gemini" else "https://api.openai.com/v1/")
        payload = {
            "model": settings.llm_model,
            "temperature": 0,
            "response_format": {"type": "json_object"},
            "messages": [{"role": "system", "content": system_prompt(condition_only=field == "condition_text")},
                         {"role": "user", "content": json.dumps({field: text}, ensure_ascii=False)}],
        }
        default_effort = "minimal" if "flash-lite" in settings.llm_model and not settings.llm_model.startswith("gemini-2.5") else "low"
        effort = settings.llm_reasoning_effort or (default_effort if settings.llm_provider == "gemini" else "")
        if effort:
            payload["reasoning_effort"] = effort
        response = await self.client.post(base.rstrip("/") + "/chat/completions", json=payload,
                                         headers={"Authorization": "Bearer " + settings.llm_api_key})
        response.raise_for_status()
        content = response.json()["choices"][0]["message"]["content"]
        if not isinstance(content, str):
            raise ValueError("Compiler returned no JSON text")
        return json.loads(content)

    async def close(self):
        await self.client.aclose()
