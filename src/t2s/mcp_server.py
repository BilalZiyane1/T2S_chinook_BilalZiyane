"""MCP server exposing the project's read-only Chinook database tools."""

from __future__ import annotations

import json
import sqlite3

from mcp.server.fastmcp import FastMCP

from t2s.config import Settings
from t2s.security import SQLExecutionError, SQLValidationError, execute_sql, get_schema, list_tables
from t2s.security import describe_table as _describe_table


def create_mcp_server(settings: Settings | None = None) -> FastMCP:
    """Create an MCP server bound to one database and its query limits."""
    config = settings or Settings.from_env()
    server = FastMCP("chinook-database")

    @server.tool()
    def lister_tables() -> str:
        """List the tables available in the read-only Chinook database."""
        try:
            return json.dumps(list_tables(config.database_path))
        except (OSError, sqlite3.Error, SQLExecutionError, ValueError) as exc:
            return f"Database error: {exc}"

    @server.tool()
    def describe_table(name: str) -> str:
        """Describe a table's columns, SQLite types, and primary-key flags."""
        try:
            return json.dumps(_describe_table(name, config.database_path))
        except (OSError, sqlite3.Error, SQLExecutionError, ValueError) as exc:
            return f"Database error: {exc}"

    @server.tool()
    def get_database_schema() -> str:
        """Return the current SQLite schema, including keys and relationships."""
        try:
            return get_schema(config.database_path)
        except (OSError, sqlite3.Error, SQLExecutionError, ValueError) as exc:
            return f"Database error: {exc}"

    @server.tool()
    def executer_sql(query: str) -> str:
        """Run one validated read-only SQLite SELECT and return JSON rows or an error."""
        try:
            rows = execute_sql(
                query,
                db_path=config.database_path,
                timeout_seconds=config.query_timeout_seconds,
                max_rows=config.max_rows,
                llm_row_cap=config.max_rows_for_answer,
            )
            return json.dumps(rows, ensure_ascii=True, default=str)
        except (
            OSError,
            sqlite3.Error,
            SQLExecutionError,
            SQLValidationError,
            ValueError,
        ) as exc:
            return f"Query error: {exc}"

    return server


mcp = create_mcp_server()


if __name__ == "__main__":
    # MCP stdio transport reserves stdout for JSON-RPC messages; do not print here.
    mcp.run(transport="stdio")
