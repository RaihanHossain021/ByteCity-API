import pytest
from fastapi.testclient import TestClient

from app.main import create_app


@pytest.fixture
def client():
    with TestClient(create_app()) as client:
        yield client


def test_health_without_llm_credentials(client):
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


@pytest.mark.parametrize("body", [b"", b"{", b"[]", b'"text"', b"null", b"1", b"true", b'{"x": NaN}', b'{"x": Infinity}', b"\xff"])
def test_bad_json_uses_400_instead_of_fastapi_422(client, body):
    response = client.post("/decide", content=body)
    assert response.status_code == 400
    assert response.json() == {"error": "MALFORMED_JSON"}


def test_session_start_is_acked_without_llm_when_rules_are_empty(client, start):
    response = client.post("/decide", json=start)
    assert response.status_code == 200
    assert response.json() == {"decision": "ACK", "reason_codes": ["NONE"], "matched_rules": [], "actions": []}


def test_unexpected_errors_have_safe_envelope(caplog):
    app = create_app()

    @app.get("/test-error")
    async def fail():
        raise RuntimeError("test failure")

    with TestClient(app, raise_server_exceptions=False) as client:
        response = client.get("/test-error")
    assert response.status_code == 500
    assert response.json() == {"error": "INTERNAL_ERROR"}
    assert "test failure" in caplog.text
