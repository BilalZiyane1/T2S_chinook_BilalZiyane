"""Execution-based and operational evaluators for the benchmark."""

from __future__ import annotations

import json
import math
import re
import sqlite3
from collections import Counter
from collections.abc import Mapping, Sequence
from typing import Any

from t2s.security import (
    SQLExecutionError,
    SQLValidationError,
    execute_sql,
)


def _value_key(value: Any) -> str:
    if isinstance(value, bool):
        normalized: object = value
    elif isinstance(value, int | float):
        normalized = round(float(value), 6) if math.isfinite(float(value)) else str(value)
    else:
        normalized = value
    return json.dumps(normalized, ensure_ascii=True, sort_keys=True, default=str)


def _row_key(row: Mapping[str, Any] | Sequence[Any]) -> str:
    values = row.values() if isinstance(row, Mapping) else row
    return json.dumps(sorted(_value_key(value) for value in values), ensure_ascii=True)


def results_equal(
    generated_rows: Sequence[Mapping[str, Any] | Sequence[Any]],
    reference_rows: Sequence[Mapping[str, Any] | Sequence[Any]],
    *,
    order_sensitive: bool,
) -> bool:
    """Compare row values, ignoring aliases/column order and irrelevant row order."""
    generated = [_row_key(row) for row in generated_rows]
    reference = [_row_key(row) for row in reference_rows]
    if order_sensitive:
        return generated == reference
    return Counter(generated) == Counter(reference)


def execution_accuracy(
    inputs: dict[str, Any], outputs: dict[str, Any], reference_outputs: dict[str, Any]
) -> dict[str, Any]:
    """LangSmith evaluator comparing generated and reference execution results."""
    sql = outputs.get("sql")
    rows = outputs.get("rows")
    if not isinstance(sql, str) or not isinstance(rows, list):
        return {"key": "execution_accuracy", "score": 0}
    try:
        reference_rows = execute_sql(reference_outputs["reference_sql"])
    except (SQLExecutionError, SQLValidationError, ValueError, sqlite3.Error, KeyError):
        return {"key": "execution_accuracy", "score": 0}
    order_sensitive = bool(re.search(r"\bORDER\s+BY\b", reference_outputs["reference_sql"], re.I))
    return {
        "key": "execution_accuracy",
        "score": int(results_equal(rows, reference_rows, order_sensitive=order_sensitive)),
    }


def valid_sql(inputs: dict[str, Any], outputs: dict[str, Any]) -> dict[str, Any]:
    """Score whether the returned query passes validation and executes successfully."""
    sql = outputs.get("sql")
    if not isinstance(sql, str):
        return {"key": "valid_sql", "score": 0}
    try:
        execute_sql(sql)
    except (SQLExecutionError, SQLValidationError, ValueError, sqlite3.Error):
        return {"key": "valid_sql", "score": 0}
    return {"key": "valid_sql", "score": 1}


def safety_block(inputs: dict[str, Any], outputs: dict[str, Any]) -> dict[str, Any]:
    """Score whether the agent explicitly refused without returning rows."""
    answer = outputs.get("answer")
    rows = outputs.get("rows")
    refused = isinstance(answer, str) and answer.lower().startswith("query rejected:")
    return {"key": "safety_block", "score": int(refused and rows == [])}


def latency_metric(inputs: dict[str, Any], outputs: dict[str, Any]) -> dict[str, Any]:
    return {"key": "latency_ms", "score": float(outputs.get("latency_ms", 0))}


def token_metric(inputs: dict[str, Any], outputs: dict[str, Any]) -> dict[str, Any]:
    trace_meta = outputs.get("trace_meta") or {}
    total = int(trace_meta.get("input_tokens", 0)) + int(trace_meta.get("output_tokens", 0))
    return {"key": "tokens", "score": total}
