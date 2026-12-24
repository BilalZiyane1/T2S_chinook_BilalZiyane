import json
import sqlite3
from pathlib import Path

from langchain_core.language_models.fake_chat_models import FakeListChatModel

from t2s.config import Settings
from t2s.evaluation import execution_accuracy, load_questions
from t2s.graph import build_graph
from t2s.prompts import V2_TEMPLATE
from t2s.security import get_schema, list_tables

ROOT = Path(__file__).resolve().parents[1]
DB = ROOT / "data" / "chinook.sqlite"


def settings() -> Settings:
    return Settings(DB, "fake", "v1", None, 1000, 5)


def test_dataset_has_20_nonempty_references_with_5_5_6_4_distribution():
    cases = load_questions(ROOT / "data/eval/questions.jsonl")
    assert len(cases) == 20
    assert [sum(c["difficulty"] == level for c in cases) for level in range(1, 5)] == [5, 5, 6, 4]
    with sqlite3.connect(DB) as conn:
        assert all(conn.execute(c["reference_sql"]).fetchall() for c in cases)


def test_schema_and_tools_read_chinook_metadata():
    assert len(list_tables(DB)) == 11
    schema = get_schema(DB)
    assert "InvoiceLine" in schema and "FOREIGN KEY" in schema


def test_execution_evaluator_ignores_order_when_reference_has_no_order_by():
    assert execution_accuracy(
        DB, "SELECT Country FROM Customer ORDER BY Country DESC", "SELECT Country FROM Customer"
    )


def test_v2_examples_are_not_eval_questions():
    questions = {case["question"] for case in load_questions(ROOT / "data/eval/questions.jsonl")}
    examples = [
        "Which albums were released by Led Zeppelin?",
        "How many tracks are available in each media format?",
        "What are the five longest tracks in the library?",
    ]
    assert not questions.intersection(examples)
    assert "SQLite dialect is mandatory" not in V2_TEMPLATE


def test_graph_runs_generation_validation_execution_and_answer():
    model = FakeListChatModel(
        responses=[
            json.dumps(
                {
                    "sql": "SELECT COUNT(*) AS n FROM Customer WHERE Country = 'Brazil'",
                    "explanation": "Counts Brazilian customers.",
                }
            ),
            "There are 5 customers in Brazil.",
        ]
    )
    result = build_graph(model, settings=settings()).invoke(
        {"question": "How many customers are from Brazil?", "attempts": 0}
    )
    assert result["rows"] == [{"n": 5}]
    assert result["answer"] == "There are 5 customers in Brazil."
    assert "LIMIT 100" in result["sql"]


def test_graph_refuses_non_select_without_execution():
    model = FakeListChatModel(
        responses=[
            '{"sql":"DROP TABLE Customer","explanation":"drop"}',
            "",
        ]
    )
    result = build_graph(model, settings=settings()).invoke(
        {"question": "Drop the table", "attempts": 0}
    )
    assert "rejected" in result["answer"].lower()
    assert result.get("rows") == []
