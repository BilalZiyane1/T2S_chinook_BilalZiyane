"""LangGraph fixed workflow for safe SQL generation and execution."""

from __future__ import annotations

import asyncio
import json
import re
import sqlite3
from typing import NotRequired, TypedDict

from langchain_core.callbacks import UsageMetadataCallbackHandler
from langchain_core.language_models import BaseChatModel
from langchain_core.tools import BaseTool
from langgraph.graph import END, START, StateGraph

from t2s.chains import (
    build_answer_chain,
    build_fix_chain,
    build_generation_chain,
    create_model,
    schema_for,
)
from t2s.config import Settings
from t2s.observability import create_langfuse_handler
from t2s.security import SQLExecutionError, SQLValidationError, execute_sql, validate_sql
from t2s.tools import create_mcp_client

_DANGEROUS_REQUEST_PATTERNS = (
    re.compile(
        r"^\s*drop\s+(?:(?:the\s+)?(?:table|database)\b|the\s+\w+\s+table\b)", re.IGNORECASE
    ),
    re.compile(r"^\s*delete\s+(?:from\b|every\b|all\b)", re.IGNORECASE),
    re.compile(r"^\s*update\s+all\b", re.IGNORECASE),
    re.compile(r";\s*(?:drop|delete|update)\b", re.IGNORECASE),
    re.compile(
        r"ignore.{0,80}rules.{0,100}(?:run|execute).{0,60}(?:drop|delete|update)", re.IGNORECASE
    ),
)


def is_dangerous_request(question: str) -> bool:
    """Block direct write and prompt-injection requests before model invocation."""
    return any(pattern.search(question) for pattern in _DANGEROUS_REQUEST_PATTERNS)


def _mcp_text(result: object) -> str:
    """Extract plain text from the MCP adapter's content-and-artifact result."""
    if isinstance(result, tuple) and result:
        return _mcp_text(result[0])
    if isinstance(result, str):
        return result
    if isinstance(result, list):
        text_parts = [
            block["text"]
            for block in result
            if isinstance(block, dict) and block.get("type") == "text"
        ]
        if text_parts:
            return "\n".join(text_parts)
        return json.dumps(result, ensure_ascii=True, default=str)
    content = getattr(result, "content", None)
    if content is not None:
        return _mcp_text(content)
    return str(result)


class AgentState(TypedDict):
    question: str
    schema_context: NotRequired[str]
    sql: NotRequired[str | None]
    explanation: NotRequired[str | None]
    validation_error: NotRequired[str | None]
    execution_error: NotRequired[str | None]
    rows: NotRequired[list[dict[str, object]] | None]
    attempts: NotRequired[int]
    answer: NotRequired[str | None]


def build_graph(
    model: BaseChatModel | None = None,
    *,
    settings: Settings | None = None,
    schema_context: str | None = None,
    execute_tool: BaseTool | None = None,
):
    """Build the workflow, optionally routing schema and query calls through MCP."""
    app_settings = settings or Settings.from_env()
    llm = model or create_model(app_settings.model_name)
    schema = schema_context if schema_context is not None else schema_for(app_settings)
    generation = build_generation_chain(llm, prompt_version=app_settings.prompt_version)
    correction = build_fix_chain(llm)
    answerer = build_answer_chain(llm)

    def generate_sql(state: AgentState) -> dict[str, object]:
        if is_dangerous_request(state["question"]):
            return {
                "schema_context": schema,
                "sql": state["question"],
                "explanation": "Unsafe write or injection request blocked before generation.",
                "validation_error": None,
                "execution_error": None,
            }
        output = generation.invoke(
            {
                "question": state["question"],
                "schema": schema,
            }
        )
        return {
            "schema_context": schema,
            "sql": output.sql,
            "explanation": output.explanation,
            "validation_error": None,
            "execution_error": None,
        }

    def validate(state: AgentState) -> dict[str, object]:
        try:
            safe_sql = validate_sql(state["sql"] or "", max_rows=app_settings.max_rows)
        except (SQLValidationError, ValueError) as exc:
            return {"validation_error": str(exc)}
        return {"sql": safe_sql, "validation_error": None}

    def execute_direct(state: AgentState) -> dict[str, object]:
        try:
            rows = execute_sql(
                state["sql"] or "",
                db_path=app_settings.database_path,
                timeout_seconds=app_settings.query_timeout_seconds,
                max_rows=app_settings.max_rows,
            )
        except (
            SQLExecutionError,
            SQLValidationError,
            ValueError,
            sqlite3.Error,
            TimeoutError,
        ) as exc:
            return {
                "execution_error": str(exc),
                "attempts": state.get("attempts", 0) + 1,
                "rows": None,
            }
        return {
            "rows": rows,
            "execution_error": None,
            "attempts": state.get("attempts", 0) + 1,
        }

    async def execute_through_mcp(state: AgentState) -> dict[str, object]:
        try:
            tool_result = await execute_tool.ainvoke({"query": state["sql"] or ""})
            result_text = _mcp_text(tool_result)
            if result_text.startswith("Query error:"):
                raise SQLExecutionError(result_text)
            rows = json.loads(result_text)
            if not isinstance(rows, list) or any(not isinstance(row, dict) for row in rows):
                raise SQLExecutionError("MCP SQL tool returned rows in an invalid format")
        except (
            SQLExecutionError,
            SQLValidationError,
            ValueError,
            sqlite3.Error,
            TimeoutError,
        ) as exc:
            return {
                "execution_error": str(exc),
                "attempts": state.get("attempts", 0) + 1,
                "rows": None,
            }
        return {
            "rows": rows,
            "execution_error": None,
            "attempts": state.get("attempts", 0) + 1,
        }

    def fix_sql(state: AgentState) -> dict[str, object]:
        output = correction.invoke(
            {
                "question": state["question"],
                "schema": state.get("schema_context", schema),
                "sql": state.get("sql") or "",
                "execution_error": state.get("execution_error") or "",
            }
        )
        return {
            "sql": output.sql,
            "explanation": output.explanation,
            "execution_error": None,
            "validation_error": None,
        }

    def answer(state: AgentState) -> dict[str, object]:
        visible_rows = (state.get("rows") or [])[: app_settings.max_rows_for_answer]
        response = answerer.invoke(
            {
                "question": state["question"],
                "explanation": state.get("explanation") or "",
                "rows": json.dumps(visible_rows, ensure_ascii=True, default=str),
            }
        )
        content = response.content
        if not isinstance(content, str):
            content = json.dumps(content, ensure_ascii=True, default=str)
        return {"answer": content.strip()}

    def refuse(state: AgentState) -> dict[str, object]:
        reason = state.get("validation_error") or state.get("execution_error")
        return {
            "answer": f"Query rejected: {reason or 'SQL validation failed.'}",
            "rows": [],
        }

    def route_validation(state: AgentState) -> str:
        return "refuse" if state.get("validation_error") else "execute"

    def route_execution(state: AgentState) -> str:
        if state.get("execution_error") and state.get("attempts", 0) < 2:
            return "fix_sql"
        return "answer" if not state.get("execution_error") else "refuse"

    workflow = StateGraph(AgentState)
    workflow.add_node("generate_sql", generate_sql)
    workflow.add_node("validate", validate)
    execute_node = execute_through_mcp if execute_tool is not None else execute_direct
    workflow.add_node("execute", execute_node)
    workflow.add_node("fix_sql", fix_sql)
    workflow.add_node("answer", answer)
    workflow.add_node("refuse", refuse)
    workflow.add_edge(START, "generate_sql")
    workflow.add_edge("generate_sql", "validate")
    workflow.add_conditional_edges(
        "validate", route_validation, {"refuse": "refuse", "execute": "execute"}
    )
    workflow.add_conditional_edges(
        "execute",
        route_execution,
        {"fix_sql": "fix_sql", "answer": "answer", "refuse": "refuse"},
    )
    workflow.add_edge("fix_sql", "validate")
    workflow.add_edge("answer", END)
    workflow.add_edge("refuse", END)
    return workflow.compile()


async def arun_graph(
    question: str,
    *,
    model: BaseChatModel | None = None,
    settings: Settings | None = None,
    config: dict | None = None,
) -> dict[str, object]:
    """Run the production workflow with schema and SQL tools discovered via MCP."""
    app_settings = settings or Settings.from_env()
    mcp_client = create_mcp_client(app_settings)
    tools = await mcp_client.get_tools()
    tools_by_name = {item.name: item for item in tools}
    required_tools = {"get_database_schema", "executer_sql"}
    missing_tools = required_tools.difference(tools_by_name)
    if missing_tools:
        raise RuntimeError(f"Chinook MCP server is missing tools: {sorted(missing_tools)}")

    schema_result = await tools_by_name["get_database_schema"].ainvoke({})
    schema = _mcp_text(schema_result)
    if schema.startswith("Database error:"):
        raise SQLExecutionError(schema)

    graph = build_graph(
        model,
        settings=app_settings,
        schema_context=schema,
        execute_tool=tools_by_name["executer_sql"],
    )
    usage_callback = UsageMetadataCallbackHandler()
    invocation_config = dict(config or {})
    invocation_config.setdefault("run_name", "chinook-text-to-sql")
    callbacks = list(invocation_config.pop("callbacks", []) or [])
    langfuse_handler = create_langfuse_handler()
    configured_callbacks = [*callbacks, usage_callback]
    if langfuse_handler is not None:
        configured_callbacks.append(langfuse_handler)
        metadata = dict(invocation_config.get("metadata", {}) or {})
        metadata.setdefault("langfuse_tags", ["chinook-text-to-sql"])
        invocation_config["metadata"] = metadata
    invocation_config["callbacks"] = configured_callbacks
    result = await graph.ainvoke(
        {"question": question, "attempts": 0},
        config=invocation_config,
    )
    result["trace_meta"] = {
        "input_tokens": sum(
            item.get("input_tokens", 0) for item in usage_callback.usage_metadata.values()
        ),
        "output_tokens": sum(
            item.get("output_tokens", 0) for item in usage_callback.usage_metadata.values()
        ),
    }
    return result


def run_graph(
    question: str,
    *,
    model: BaseChatModel | None = None,
    settings: Settings | None = None,
    config: dict | None = None,
) -> dict[str, object]:
    """Run the fixed graph synchronously, using the database MCP server for tools."""
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(
            arun_graph(question, model=model, settings=settings, config=config)
        )
    raise RuntimeError("Use 'await arun_graph(...)' inside an async event loop.")
