"""Twiggy Genie FastAPI application entrypoint with mounted `/mcp` Streamable HTTP server."""

import asyncio
import logging
import uuid
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text

from app.api.auth import router as auth_router
from app.api.chat import router as chat_router
from app.api.commerce import router as commerce_router
from app.core.config import get_settings
from app.core.errors import TwiggyError
from app.core.logging import configure_logging, request_id_var
from app.database.session import get_engine
from app.mcp.server import create_authenticated_mcp_app
from app.services.simulator import run_order_simulator_loop

logger = logging.getLogger(__name__)


def create_app(*, enable_simulator: bool = True) -> FastAPI:
    settings = get_settings()
    mcp_srv, mcp_asgi = create_authenticated_mcp_app()

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        configure_logging(settings.log_level)
        stop_event = asyncio.Event()
        sim_task = None
        if enable_simulator:
            sim_task = asyncio.create_task(run_order_simulator_loop(settings, stop_event))

        async with mcp_srv.session_manager.run():
            logger.info("Twiggy Genie API + MCP (/mcp) started [env=%s]", settings.app_env)
            try:
                yield
            finally:
                stop_event.set()
                if sim_task:
                    sim_task.cancel()
                    try:
                        await sim_task
                    except asyncio.CancelledError:
                        pass
                logger.info("Twiggy Genie API stopped")

    app = FastAPI(
        title=settings.app_name,
        version="1.0.0",
        description="Twiggy Commerce REST API, Remote MCP Server (/mcp), and Genie Agent Orchestrator.",
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=["Mcp-Session-Id", "X-Request-Id"],
    )

    @app.middleware("http")
    async def request_id_middleware(request: Request, call_next):
        rid = request.headers.get("X-Request-Id") or uuid.uuid4().hex[:16]
        token = request_id_var.set(rid)
        try:
            response = await call_next(request)
            response.headers["X-Request-Id"] = rid
            return response
        finally:
            request_id_var.reset(token)

    @app.middleware("http")
    async def mcp_exact_path_middleware(request: Request, call_next):
        # Avoid Starlette Mount 307 redirect on exact `/mcp` requests (breaks some POST MCP clients).
        if request.scope.get("path") == "/mcp":
            request.scope["path"] = "/mcp/"
        return await call_next(request)

    @app.exception_handler(TwiggyError)
    async def twiggy_error_handler(_request: Request, exc: TwiggyError):
        return JSONResponse(status_code=exc.http_status, content=exc.to_dict())

    @app.get("/api/health", tags=["system"])
    def health() -> dict:
        db_status = "unconfigured"
        if settings.normalized_database_url:
            try:
                with get_engine().connect() as conn:
                    conn.execute(text("SELECT 1"))
                db_status = "ok"
            except Exception as exc:
                db_status = f"error: {type(exc).__name__}"
        return {
            "status": "ok",
            "service": settings.app_name,
            "database": db_status,
            "mcp_endpoint": "/mcp",
            "llm_provider": settings.llm_provider,
            "llm_configured": bool(settings.gemini_api_key),
        }

    app.include_router(auth_router)
    app.include_router(commerce_router)
    app.include_router(chat_router)

    # Mount authenticated official MCP Streamable HTTP server at exact `/mcp`
    app.mount("/mcp", mcp_asgi)

    return app


app = create_app()
