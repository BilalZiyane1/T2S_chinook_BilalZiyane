"""Environment-backed application configuration."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv


def _project_root() -> Path:
    configured_root = os.getenv("PROJECT_ROOT")
    if configured_root:
        return Path(configured_root).resolve()

    for candidate in (Path.cwd(), Path(__file__).resolve().parents[2]):
        if (candidate / "data" / "chinook.sqlite").is_file():
            return candidate
    return Path.cwd()


PROJECT_ROOT = _project_root()


@dataclass(frozen=True)
class Settings:
    database_path: Path
    model_name: str
    prompt_version: str
    api_key: str | None
    max_question_chars: int
    request_timeout_seconds: float
    query_timeout_seconds: float = 5.0
    max_rows: int = 100
    max_rows_for_answer: int = 20

    @classmethod
    def from_env(cls) -> Settings:
        load_dotenv(PROJECT_ROOT / ".env", override=False)
        prompt_version = os.getenv("PROMPT_VERSION", "v1").lower()
        if prompt_version not in {"v1", "v2"}:
            raise ValueError("PROMPT_VERSION must be either 'v1' or 'v2'.")

        database_path = Path(os.getenv("DATABASE_PATH", "data/chinook.sqlite"))
        if not database_path.is_absolute():
            database_path = PROJECT_ROOT / database_path

        max_question_chars = int(os.getenv("MAX_QUESTION_CHARS", "1000"))
        request_timeout_seconds = float(os.getenv("REQUEST_TIMEOUT_SECONDS", "30"))
        query_timeout_seconds = float(os.getenv("QUERY_TIMEOUT_SECONDS", "5"))
        max_rows = int(os.getenv("MAX_ROWS", "100"))
        max_rows_for_answer = int(os.getenv("MAX_ROWS_FOR_ANSWER", "20"))
        if max_question_chars < 1:
            raise ValueError("MAX_QUESTION_CHARS must be positive.")
        if request_timeout_seconds <= 0:
            raise ValueError("REQUEST_TIMEOUT_SECONDS must be positive.")
        if query_timeout_seconds <= 0:
            raise ValueError("QUERY_TIMEOUT_SECONDS must be positive.")
        if not 1 <= max_rows <= 10_000:
            raise ValueError("MAX_ROWS must be between 1 and 10000.")
        if not 1 <= max_rows_for_answer <= max_rows:
            raise ValueError("MAX_ROWS_FOR_ANSWER must be between 1 and MAX_ROWS.")

        return cls(
            database_path=database_path,
            model_name=os.getenv("MODEL_NAME", "openai/gpt-oss-20b"),
            prompt_version=prompt_version,
            api_key=os.getenv("API_KEY"),
            max_question_chars=max_question_chars,
            request_timeout_seconds=request_timeout_seconds,
            query_timeout_seconds=query_timeout_seconds,
            max_rows=max_rows,
            max_rows_for_answer=max_rows_for_answer,
        )
