"""LangChain tools for read-only schema inspection and query execution."""

from __future__ import annotations

import json
import sqlite3

from langchain_core.tools import tool

from t2s.config import Settings
from t2s.security import (
    SQLExecutionError,
    SQLValidationError,
    execute_sql,
    list_tables,
)
from t2s.security import describe_table as _describe_table


def create_tools(settings: Settings | None = None):
    """Bind the schema and query tools to a database and its resource limits."""
    config = settings or Settings.from_env()

    @tool
    def lister_tables() -> str:
        """List the tables available in the read-only Chinook database."""
        try:
            return json.dumps(list_tables(config.database_path))
        except (OSError, sqlite3.Error, SQLExecutionError, ValueError) as exc:
            return f"Database error: {exc}"

    @tool
    def describe_table(name: str) -> str:
        """Describe a table's columns and SQLite types."""
        try:
            columns = _describe_table(name, config.database_path)
            return json.dumps(columns)
        except (OSError, sqlite3.Error, SQLExecutionError, ValueError) as exc:
            return f"Database error: {exc}"

    @tool
    def executer_sql(query: str) -> str:
        """Execute one validated, read-only SQLite SELECT and return JSON rows or an error."""
        try:
            rows = execute_sql(
                query,
                db_path=config.database_path,
                timeout_seconds=config.query_timeout_seconds,
                max_rows=config.max_rows,
                llm_row_cap=config.max_rows_for_answer,
            )
            return json.dumps(rows, ensure_ascii=True, default=str)
        except (OSError, sqlite3.Error, SQLExecutionError, SQLValidationError, ValueError) as exc:
            return f"Query error: {exc}"

    return [lister_tables, describe_table, executer_sql]


SCHEMA_TOOLS = create_tools()
