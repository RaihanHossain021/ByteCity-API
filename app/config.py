"""Environment configuration; credentials are not required for health checks."""

import math
import os
from dataclasses import dataclass, field
from collections.abc import Mapping


@dataclass(frozen=True)
class Settings:
    port: int = 8000
    llm_provider: str = "openai"
    llm_model: str = ""
    llm_api_key: str = field(default="", repr=False)
    compile_timeout_s: float = 6.0
    llm_base_url: str = ""
    llm_reasoning_effort: str = ""

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> "Settings":
        values = os.environ if env is None else env
        port = int(values.get("PORT", "8000"))
        timeout = float(values.get("COMPILE_TIMEOUT_S", "6"))
        if not 1 <= port <= 65535:
            raise ValueError("PORT must be between 1 and 65535")
        if not math.isfinite(timeout) or timeout <= 0:
            raise ValueError("COMPILE_TIMEOUT_S must be finite and positive")
        return cls(
            port=port,
            llm_provider=values.get("LLM_PROVIDER", "openai"),
            llm_model=values.get("LLM_MODEL", ""),
            llm_api_key=values.get("LLM_API_KEY", ""),
            compile_timeout_s=timeout,
            llm_base_url=values.get("LLM_BASE_URL", ""),
            llm_reasoning_effort=values.get("LLM_REASONING_EFFORT", ""),
        )
