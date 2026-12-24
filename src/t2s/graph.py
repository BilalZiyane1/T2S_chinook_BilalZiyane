"""LangGraph fixed workflow for safe SQL generation and execution."""

from __future__ import annotations

import json
import re
import sqlite3
from typing import NotRequired, TypedDict

from langchain_core.callbacks import UsageMetadataCallbackHandler
from langchain_core.language_models import BaseChatModel
from langgraph.graph import END, START, StateGraph

from t2s.chains import (
    build_answer_chain,
    build_fix_chain,
    build_generation_chain,
    create_model,
    schema_for,
)
from t2s.config import Settings
from t2s.security import SQLExecutionError, SQLValidationError, execute_sql, validate_sql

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
):
    """Build and compile the generate -> validate -> execute -> answer state machine."""
    app_settings = settings or Settings.from_env()
    llm = model or create_model(app_settings.model_name)
    schema = schema_for(app_settings)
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

    def execute(state: AgentState) -> dict[str, object]:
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
    workflow.add_node("execute", execute)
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


def run_graph(
    question: str,
    *,
    model: BaseChatModel | None = None,
    settings: Settings | None = None,
    config: dict | None = None,
) -> dict[str, object]:
    """Run the fixed workflow for one user question."""
    app_settings = settings or Settings.from_env()
    graph = build_graph(model, settings=app_settings)
    usage_callback = UsageMetadataCallbackHandler()
    invocation_config = dict(config or {})
    callbacks = list(invocation_config.pop("callbacks", []) or [])
    invocation_config["callbacks"] = [*callbacks, usage_callback]
    result = graph.invoke(
        {"question": question, "attempts": 0},
        config=invocation_config,
    )
    token_counts = {
        "input_tokens": sum(
            item.get("input_tokens", 0) for item in usage_callback.usage_metadata.values()
        ),
        "output_tokens": sum(
            item.get("output_tokens", 0) for item in usage_callback.usage_metadata.values()
        ),
    }
    result["trace_meta"] = token_counts
    return result
