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


def test_decide_reports_unimplemented_instead_of_fake_decision(client):
    response = client.post("/decide", json={"type": "SESSION_START"})
    assert response.status_code == 501
    assert response.json() == {"error": "NOT_IMPLEMENTED"}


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
