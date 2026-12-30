"""FastAPI service exposing the fixed text-to-SQL workflow."""

from __future__ import annotations

import asyncio
import hmac
import logging
from collections.abc import Callable
from pathlib import Path
from time import perf_counter

from fastapi import FastAPI, Header, HTTPException
from fastapi.staticfiles import StaticFiles
from starlette.concurrency import run_in_threadpool

from t2s.config import Settings
from t2s.graph import arun_graph
from t2s.schemas import AskRequest, AskResponse

logger = logging.getLogger(__name__)


def create_app(
    agent_runner: Callable[[str], dict[str, object]] | None = None,
    *,
    api_key: str | None = None,
    settings: Settings | None = None,
) -> FastAPI:
    """Create an API app; inject a runner and key for deterministic tests."""
    app_settings = settings or Settings.from_env()
    runner_is_injected = agent_runner is not None
    runner = agent_runner
    expected_key = api_key if api_key is not None else app_settings.api_key
    app = FastAPI(title="Chinook Text-to-SQL Agent", version="0.1.0")

    @app.get("/health")
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.post("/ask", response_model=AskResponse)
    async def ask(
        request: AskRequest,
        x_api_key: str | None = Header(default=None, alias="X-API-Key"),
    ) -> AskResponse:
        if expected_key is None:
            raise HTTPException(status_code=503, detail="API key authentication is not configured.")
        if x_api_key is None or not hmac.compare_digest(x_api_key, expected_key):
            raise HTTPException(status_code=401, detail="Invalid or missing API key.")
        if len(request.question) > app_settings.max_question_chars:
            raise HTTPException(
                status_code=413,
                detail=f"Question exceeds {app_settings.max_question_chars} characters.",
            )

        started = perf_counter()
        try:
            if runner_is_injected:
                result = await run_in_threadpool(runner, request.question)
                if perf_counter() - started > app_settings.request_timeout_seconds:
                    raise TimeoutError
            else:
                async with asyncio.timeout(app_settings.request_timeout_seconds):
                    result = await arun_graph(request.question, settings=app_settings)
        except TimeoutError as exc:
            raise HTTPException(status_code=504, detail="The request timed out.") from exc
        except Exception as exc:
            logger.exception("Text-to-SQL workflow failed")
            raise HTTPException(
                status_code=502,
                detail="The query service could not complete this request. Check the server logs.",
            ) from exc

        answer = result.get("answer")
        rows = result.get("rows")
        sql = result.get("sql")
        attempts = result.get("attempts", 0)
        if not isinstance(answer, str) or not isinstance(rows, list):
            raise HTTPException(status_code=500, detail="The agent returned an invalid response.")
        if sql is not None and not isinstance(sql, str):
            raise HTTPException(status_code=500, detail="The agent returned invalid SQL.")
        if not isinstance(attempts, int):
            raise HTTPException(
                status_code=500, detail="The agent returned an invalid attempt count."
            )

        return AskResponse(
            answer=answer,
            sql=sql,
            rows=rows,
            attempts=attempts,
            latency_ms=round((perf_counter() - started) * 1000, 2),
        )

    # Serve the built React app from the same origin when its assets exist.
    # During development, Vite serves the UI and proxies API calls to this app.
    frontend_dist = Path(__file__).resolve().parents[2] / "frontend" / "dist"
    if (frontend_dist / "index.html").is_file():
        app.mount("/", StaticFiles(directory=frontend_dist, html=True), name="frontend")

    return app


app = create_app()
