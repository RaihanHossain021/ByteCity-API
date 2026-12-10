import pytest

from app.config import Settings


def test_settings_defaults_and_overrides():
    assert Settings.from_env({}) == Settings()
    settings = Settings.from_env({"PORT": "8123", "COMPILE_TIMEOUT_S": "2.5", "LLM_API_KEY": "secret"})
    assert settings.port == 8123
    assert settings.compile_timeout_s == 2.5
    assert settings.llm_api_key == "secret"
    assert "secret" not in repr(settings)


@pytest.mark.parametrize("env", [{"PORT": "0"}, {"PORT": "65536"}, {"PORT": "bad"}, {"COMPILE_TIMEOUT_S": "0"}, {"COMPILE_TIMEOUT_S": "nan"}, {"COMPILE_TIMEOUT_S": "inf"}, {"COMPILE_TIMEOUT_S": "7.1"}])
def test_invalid_config_fails_at_startup(env):
    with pytest.raises(ValueError):
        Settings.from_env(env)
