"""Phase 0 HTTP application. Run with exactly one Uvicorn worker."""

import json
import logging

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from app.config import Settings
from app.errors import error

logger = logging.getLogger(__name__)


def reject_nonfinite(value: str) -> None:
    raise ValueError(f"Invalid JSON constant: {value}")


def create_app(settings: Settings | None = None) -> FastAPI:
    application = FastAPI(title="Night Watch", version="0.1.0")
    application.state.settings = settings if settings is not None else Settings.from_env()

    @application.exception_handler(Exception)
    async def unexpected_error(request: Request, exc: Exception) -> JSONResponse:
        logger.error("Unhandled request error", exc_info=(type(exc), exc, exc.__traceback__))
        status, body = error("INTERNAL_ERROR")
        return JSONResponse(body, status_code=status)

    @application.get("/health")
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    @application.post("/decide", responses={400: {}, 501: {}})
    async def decide(request: Request) -> JSONResponse:
        try:
            event = json.loads(await request.body(), parse_constant=reject_nonfinite)
        except (ValueError, UnicodeDecodeError):
            status, body = error("MALFORMED_JSON")
            return JSONResponse(body, status_code=status)
        if not isinstance(event, dict):
            status, body = error("MALFORMED_JSON")
            return JSONResponse(body, status_code=status)
        status, body = error("NOT_IMPLEMENTED")
        return JSONResponse(body, status_code=status)

    return application


app = create_app()
