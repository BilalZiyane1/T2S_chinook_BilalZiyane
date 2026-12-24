import asyncio
from pathlib import Path

import httpx

from t2s.api import create_app
from t2s.config import Settings


def make_settings() -> Settings:
    return Settings(
        database_path=Path("unused.sqlite"),
        model_name="fake",
        prompt_version="v1",
        api_key=None,
        max_question_chars=10,
        request_timeout_seconds=2,
    )


def request(app, method: str, path: str, **kwargs):
    async def send():
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            return await client.request(method, path, **kwargs)

    return asyncio.run(send())


def test_api_requires_valid_api_key():
    app = create_app(
        lambda question: {"answer": question, "sql": "SELECT 1", "rows": [], "attempts": 1},
        api_key="test-key",
        settings=make_settings(),
    )

    response = request(app, "POST", "/ask", json={"question": "hello"})
    assert response.status_code == 401

    response = request(
        app, "POST", "/ask", json={"question": "hello"}, headers={"X-API-Key": "test-key"}
    )
    assert response.status_code == 200
    assert response.json()["answer"] == "hello"
    assert response.json()["sql"] == "SELECT 1"
    assert response.json()["attempts"] == 1


def test_api_rejects_questions_above_configured_size():
    app = create_app(
        lambda question: {"answer": question, "sql": None, "rows": [], "attempts": 0},
        api_key="test-key",
        settings=make_settings(),
    )

    response = request(
        app,
        "POST",
        "/ask",
        json={"question": "this question is too long"},
        headers={"X-API-Key": "test-key"},
    )
    assert response.status_code == 413
