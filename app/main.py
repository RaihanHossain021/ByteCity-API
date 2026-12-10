"""Night Watch HTTP entry points; run one process with one worker."""
import json
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from app.compiler.cache import Compiler
from app.compiler.llm import LLMClient
from app.config import Settings
from app.errors import ApiError, error
from app.pipeline import Pipeline
from app.sequencer import Sequencer
from app.session import SessionState
from app.validation import validate, validate_accounts

logger = logging.getLogger(__name__)

def reject_nonfinite(value):
    raise ValueError("Invalid JSON constant")

def create_app(settings=None, compiler=None):
    settings = settings if settings is not None else Settings.from_env()
    translator = LLMClient(settings) if compiler is None else None
    compiler = Compiler(translator,settings.compile_timeout_s) if compiler is None else compiler
    pipeline = Pipeline(compiler)
    sessions = {}

    @asynccontextmanager
    async def lifespan(application):
        try:
            yield
        finally:
            for session in sessions.values():
                await session.sequencer.close()
            await compiler.close()
            if translator is not None:
                await translator.close()

    application = FastAPI(title="Night Watch",version="0.3.0",lifespan=lifespan)
    application.state.settings = settings
    application.state.sessions = sessions
    application.state.compiler = compiler

    @application.exception_handler(ApiError)
    async def api_error(request, exc):
        return JSONResponse(exc.body,status_code=exc.status)

    @application.exception_handler(Exception)
    async def unexpected_error(request, exc):
        logger.error("Unhandled request error",exc_info=(type(exc),exc,exc.__traceback__))
        status,body = error("INTERNAL_ERROR")
        return JSONResponse(body,status_code=status)

    @application.get("/health")
    async def health():
        return {"status":"ok"}

    @application.post("/decide", responses={400:{},409:{},422:{}})
    async def decide(request: Request):
        try:
            event = json.loads(await request.body(),parse_constant=reject_nonfinite)
        except (ValueError,UnicodeDecodeError):
            raise ApiError("MALFORMED_JSON") from None
        if type(event) is not dict:
            raise ApiError("MALFORMED_JSON")
        validate(event)
        sid = event["session_id"]
        session = sessions.get(sid)
        if session is None:
            if event["type"] != "SESSION_START":
                raise ApiError("UNKNOWN_SESSION")
            session = SessionState.from_start(event)
            async def process(item):
                return await pipeline.process(session,item)
            session.sequencer = Sequencer(process,session.config["gap_timeout_ms"])
            # No await occurs between lookup and registration.
            sessions[sid] = session
        validate_accounts(event,session.accounts)
        status,body = await session.sequencer.submit(event)
        return JSONResponse(body,status_code=status)

    return application

app = create_app()
