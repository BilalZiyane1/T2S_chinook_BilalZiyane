import asyncio
import time
from dataclasses import replace
from pathlib import Path

import httpx

from t2s.api import create_app
from t2s.config import Settings


def request(app, **kwargs):
    async def send():
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            return await client.post("/ask", **kwargs)

    return asyncio.run(send())


def test_api_refuses_to_serve_when_api_key_is_unconfigured():
    settings = Settings(Path("unused.sqlite"), "fake", "v1", None, 1000, 2)
    app = create_app(
        lambda question: {"answer": question, "sql": None, "rows": [], "attempts": 0},
        settings=settings,
    )

    response = request(app, json={"question": "hello"})

    assert response.status_code == 503


def test_api_times_out_a_slow_runner():
    def slow_runner(question: str) -> dict[str, object]:
        time.sleep(0.1)
        return {"answer": question, "sql": None, "rows": [], "attempts": 0}

    settings = replace(
        Settings(Path("unused.sqlite"), "fake", "v1", None, 1000, 2),
        request_timeout_seconds=0.01,
    )
    app = create_app(slow_runner, api_key="test-key", settings=settings)

    response = request(
        app,
        json={"question": "hello"},
        headers={"X-API-Key": "test-key"},
    )

    assert response.status_code == 504
