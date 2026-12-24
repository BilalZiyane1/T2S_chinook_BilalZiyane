"""Result-based benchmark scoring and LangSmith dataset upload helpers."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from t2s.config import PROJECT_ROOT
from t2s.evaluators import results_equal
from t2s.security import (
    SQLExecutionError,
    SQLValidationError,
    execute_sql,
)


def load_questions(
    path: str | Path = PROJECT_ROOT / "data" / "eval" / "questions.jsonl",
) -> list[dict[str, Any]]:
    """Load newline-delimited evaluation records."""
    with Path(path).open(encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]


def execution_accuracy(
    database_path: str | Path,
    generated_sql: str,
    reference_sql: str,
) -> bool:
    """Compare read-only result sets, honoring reference ordering when specified."""
    try:
        generated_rows = execute_sql(generated_sql, db_path=database_path)
        reference_rows = execute_sql(reference_sql, db_path=database_path)
    except (SQLExecutionError, SQLValidationError, ValueError):
        return False
    return results_equal(
        generated_rows,
        reference_rows,
        order_sensitive=bool(re.search(r"\bORDER\s+BY\b", reference_sql, re.IGNORECASE)),
    )


def upload_dataset(
    name: str,
    questions_path: str | Path = PROJECT_ROOT / "data" / "eval" / "questions.jsonl",
) -> str:
    """Create a LangSmith dataset if it does not exist, then return its ID."""
    from langsmith import Client

    client = Client()
    existing = list(client.list_datasets(dataset_name=name))
    if existing:
        return str(existing[0].id)

    dataset = client.create_dataset(
        dataset_name=name,
        description="Difficulty-tagged Chinook Text-to-SQL benchmark.",
    )
    cases = load_questions(questions_path)
    client.create_examples(
        dataset_id=dataset.id,
        inputs=[{"question": case["question"], "difficulty": case["difficulty"]} for case in cases],
        outputs=[{"reference_sql": case["reference_sql"]} for case in cases],
    )
    return str(dataset.id)
