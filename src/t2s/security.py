"""SQLite query validation and bounded, read-only execution helpers."""

from __future__ import annotations

import re
import sqlite3
import time
from pathlib import Path
from typing import Any

try:
    import sqlglot
    from sqlglot import exp
except ImportError:  # Keep import errors actionable for application startup.
    sqlglot = None
    exp = None


class SQLValidationError(ValueError):
    """Raised when SQL is outside the supported read-only SELECT subset."""


class SQLExecutionError(RuntimeError):
    """Raised when read-only execution fails or exceeds a resource limit."""


# A lexical first gate. SQLGlot remains the authoritative structural validator.
_ALLOWED_START = re.compile(r"^\s*(?:SELECT|WITH)\b", re.IGNORECASE)
_FORBIDDEN_WORDS = re.compile(
    r"\b(?:PRAGMA|ATTACH|DETACH|INSERT|UPDATE|DELETE|REPLACE|CREATE|ALTER|DROP|"
    r"VACUUM|REINDEX|ANALYZE|BEGIN|COMMIT|ROLLBACK|SAVEPOINT|RELEASE)\b",
    re.IGNORECASE,
)
_FORBIDDEN_FUNCTIONS = {"load_extension"}
_MAX_LIMIT = 100


def _readonly_uri(database_path: str | Path) -> str:
    """Build an encoded SQLite file URI so special path characters stay literal."""
    return f"{Path(database_path).resolve().as_uri()}?mode=ro"


def validate_sql(sql: str, limit: int = _MAX_LIMIT, *, max_rows: int | None = None) -> str:
    """Validate one SQLite SELECT and return it wrapped with a hard row limit.

    Raises SQLValidationError for malformed, multi-statement, or mutating SQL.
    The limit wrapper also bounds rows read by downstream consumers.
    """
    if max_rows is not None:
        limit = max_rows
    if not isinstance(sql, str) or not sql.strip():
        raise SQLValidationError("SQL must be a non-empty string")
    if not 1 <= limit <= 10_000:
        raise ValueError("limit must be between 1 and 10000")
    if sqlglot is None:
        raise RuntimeError("sqlglot is required for SQL validation; install project dependencies")
    if not _ALLOWED_START.match(sql):
        raise SQLValidationError("Only a single SELECT or WITH ... SELECT query is allowed")
    # SQLGlot strips comments during parsing; a lexical gate also catches forbidden
    # tokens in comments/strings (conservative by design for generated queries).
    if _FORBIDDEN_WORDS.search(sql):
        raise SQLValidationError("Query contains a forbidden SQL operation")
    try:
        statements = sqlglot.parse(sql, read="sqlite")
    except Exception as exc:
        raise SQLValidationError(f"Could not parse SQLite query: {exc}") from exc
    statements = [stmt for stmt in statements if stmt is not None]
    if len(statements) != 1:
        raise SQLValidationError("Exactly one SQL statement is allowed")
    tree = statements[0]
    if not isinstance(tree, exp.Select):
        raise SQLValidationError("Only SELECT queries are allowed")
    forbidden_types = tuple(
        cls
        for cls in (
            getattr(exp, name, None)
            for name in (
                "Insert",
                "Update",
                "Delete",
                "Create",
                "Drop",
                "Alter",
                "Command",
                "Transaction",
            )
        )
        if cls is not None
    )
    for node in tree.walk():
        if isinstance(node, forbidden_types):
            raise SQLValidationError("Query contains a forbidden SQL operation")
        if isinstance(node, exp.Func):
            fname = (node.sql_name() or "").lower()
            if fname in _FORBIDDEN_FUNCTIONS:
                raise SQLValidationError(f"Function {fname} is not allowed")
        if isinstance(node, exp.Anonymous) and node.name.lower() in _FORBIDDEN_FUNCTIONS:
            raise SQLValidationError(f"Function {node.name} is not allowed")
    # Reparse when wrapping to normalize harmless trailing semicolons/comments.
    query = tree.sql(dialect="sqlite")
    return f"SELECT * FROM ({query}) AS _bounded_result LIMIT {int(limit)}"


def execute_read_only(
    database_path: str | Path,
    sql: str,
    *,
    timeout_seconds: float = 5.0,
    max_rows: int = _MAX_LIMIT,
    llm_row_cap: int = 50,
) -> list[dict[str, Any]]:
    """Execute validated SQL through SQLite read-only mode and return capped rows.

    `max_rows` caps database results. `llm_row_cap` is a second, smaller cap for
    rows that can be passed to an LLM. Execution errors are surfaced as
    SQLExecutionError; tool adapters may convert that to text for the LLM.
    """
    if timeout_seconds <= 0:
        raise ValueError("timeout_seconds must be positive")
    if not 1 <= llm_row_cap <= max_rows:
        raise ValueError("llm_row_cap must be between 1 and max_rows")
    bounded_sql = validate_sql(sql, limit=max_rows)
    path = Path(database_path).resolve()
    if not path.is_file():
        raise SQLExecutionError(f"Database file not found: {path}")
    uri = _readonly_uri(path)
    deadline = time.monotonic() + timeout_seconds
    conn: sqlite3.Connection | None = None

    def check_deadline() -> int:
        return 1 if time.monotonic() > deadline else 0

    try:
        conn = sqlite3.connect(uri, uri=True)
        conn.execute("PRAGMA query_only = ON")
        conn.set_progress_handler(check_deadline, 1000)
        cursor = conn.execute(bounded_sql)
        columns = [d[0] for d in cursor.description or ()]
        rows = cursor.fetchmany(llm_row_cap)
        if time.monotonic() > deadline:
            raise SQLExecutionError(f"Query exceeded {timeout_seconds:g}s timeout")
        return [dict(zip(columns, row)) for row in rows]
    except SQLExecutionError:
        raise
    except sqlite3.Error as exc:
        if time.monotonic() > deadline:
            raise SQLExecutionError(f"Query exceeded {timeout_seconds:g}s timeout") from exc
        raise SQLExecutionError(f"SQLite query failed: {exc}") from exc
    finally:
        if conn is not None:
            conn.close()


def get_schema(db_path: str | Path) -> str:
    """Return compact SQLite schema with columns, primary keys, and foreign keys."""
    path = Path(db_path).resolve()
    uri = _readonly_uri(path)
    try:
        with sqlite3.connect(uri, uri=True) as conn:
            tables = conn.execute(
                "SELECT name FROM sqlite_master "
                "WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
            ).fetchall()
            lines: list[str] = []
            for (table,) in tables:
                escaped_table = table.replace('"', '""')
                columns = conn.execute(f'PRAGMA table_info("{escaped_table}")').fetchall()
                foreign_keys = conn.execute(
                    f'PRAGMA foreign_key_list("{escaped_table}")'
                ).fetchall()
                parts = [
                    f"{name} {kind or 'ANY'}" + (" PRIMARY KEY" if primary else "")
                    for _, name, kind, _, _, primary in columns
                ]
                parts.extend(
                    f"FOREIGN KEY ({source}) REFERENCES {target}({destination})"
                    for _, _, target, source, destination, *_ in foreign_keys
                )
                lines.append(f"{table}({', '.join(parts)})")
            return "\n".join(lines)
    except sqlite3.Error as exc:
        raise SQLExecutionError(f"Could not read SQLite schema: {exc}") from exc


def list_tables(db_path: str | Path) -> list[str]:
    """List user tables from SQLite metadata."""
    uri = _readonly_uri(db_path)
    with sqlite3.connect(uri, uri=True) as conn:
        return [
            row[0]
            for row in conn.execute(
                "SELECT name FROM sqlite_master "
                "WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
            )
        ]


def describe_table(name: str, db_path: str | Path) -> list[dict[str, str]]:
    """Return column names, types, and primary-key flags for a table."""
    if name not in list_tables(db_path):
        raise ValueError(f"Unknown table: {name}")
    uri = _readonly_uri(db_path)
    escaped_name = name.replace('"', '""')
    with sqlite3.connect(uri, uri=True) as conn:
        return [
            {"name": row[1], "type": row[2] or "ANY", "primary_key": bool(row[5])}
            for row in conn.execute(f'PRAGMA table_info("{escaped_name}")')
        ]


def execute_sql(
    sql: str,
    *,
    db_path: str | Path | None = None,
    timeout_seconds: float = 5.0,
    max_rows: int = _MAX_LIMIT,
    llm_row_cap: int | None = None,
) -> list[dict[str, Any]]:
    """Compatibility entry point used by the LangGraph application."""
    if db_path is None:
        from t2s.config import Settings

        db_path = Settings.from_env().database_path
    return execute_read_only(
        db_path,
        sql,
        timeout_seconds=timeout_seconds,
        max_rows=max_rows,
        llm_row_cap=min(llm_row_cap if llm_row_cap is not None else max_rows, max_rows),
    )
