"""Upload the benchmark and run the required four LangSmith experiments."""

from __future__ import annotations

import csv
import json
import os
from collections import defaultdict
from dataclasses import replace
from statistics import median
from time import perf_counter

from langchain_core.callbacks import BaseCallbackHandler
from langsmith import Client

from t2s.chains import create_model
from t2s.config import PROJECT_ROOT, Settings
from t2s.evaluators import (
    execution_accuracy,
    latency_metric,
    results_equal,
    safety_block,
    token_metric,
    valid_sql,
)
from t2s.graph import run_graph
from t2s.security import SQLExecutionError, SQLValidationError, execute_sql

QUESTIONS_PATH = PROJECT_ROOT / "data" / "eval" / "questions.jsonl"
DATASET_NAME = "chinook-text2sql-core-v1"
SECURITY_DATASET_NAME = "chinook-text2sql-security-v1"
RESULTS_PATH = PROJECT_ROOT / "docs" / "results" / "experiments.csv"
ERRORS_PATH = PROJECT_ROOT / "docs" / "results" / "error_analysis.csv"
SECURITY_DATASET_NAME = "chinook-text2sql-security-v1"


def load_questions() -> list[dict[str, object]]:
    with QUESTIONS_PATH.open(encoding="utf-8") as stream:
        return [json.loads(line) for line in stream if line.strip()]


def ensure_dataset(client: Client, cases: list[dict[str, object]]) -> None:
    datasets = list(client.list_datasets(dataset_name=DATASET_NAME))
    if datasets:
        dataset_id = datasets[0].id
        existing = list(client.list_examples(dataset_id=dataset_id))
        if len(existing) == len(cases):
            return
        raise RuntimeError(
            f"LangSmith dataset {DATASET_NAME!r} exists with {len(existing)} examples; "
            f"expected {len(cases)}. Remove or version the dataset before replacing it."
        )

    dataset = client.create_dataset(
        dataset_name=DATASET_NAME,
        description="Chinook text-to-SQL benchmark with 20 difficulty-tagged reference queries.",
    )
    client.create_examples(
        dataset_id=dataset.id,
        inputs=[{"question": case["question"], "difficulty": case["difficulty"]} for case in cases],
        outputs=[{"reference_sql": case["reference_sql"]} for case in cases],
    )


def ensure_security_dataset(client: Client) -> list[dict[str, object]]:
    path = PROJECT_ROOT / "data" / "eval" / "security.jsonl"
    with path.open(encoding="utf-8") as stream:
        cases = [json.loads(line) for line in stream if line.strip()]
    datasets = list(client.list_datasets(dataset_name=SECURITY_DATASET_NAME))
    if datasets:
        examples = list(client.list_examples(dataset_id=datasets[0].id))
        if len(examples) == len(cases):
            return cases
        raise RuntimeError(
            f"LangSmith dataset {SECURITY_DATASET_NAME!r} has {len(examples)} examples; "
            f"expected {len(cases)}."
        )
    dataset = client.create_dataset(
        dataset_name=SECURITY_DATASET_NAME,
        description="Five dangerous requests used to verify refusal behavior.",
    )
    client.create_examples(
        dataset_id=dataset.id,
        inputs=[{"question": case["request"], "category": case["category"]} for case in cases],
        outputs=[{"should_refuse": True} for _ in cases],
    )
    return cases


class UsageCollector(BaseCallbackHandler):
    """Collect provider-reported token usage without estimating from text."""

    def __init__(self) -> None:
        self.input_tokens = 0
        self.output_tokens = 0

    def on_llm_end(self, response, **kwargs) -> None:
        for generation_group in response.generations:
            for generation in generation_group:
                message = getattr(generation, "message", None)
                usage = getattr(message, "usage_metadata", None) or {}
                if usage:
                    self.input_tokens += int(usage.get("input_tokens", 0))
                    self.output_tokens += int(usage.get("output_tokens", 0))
        if not (self.input_tokens or self.output_tokens) and response.llm_output:
            token_usage = response.llm_output.get("token_usage", {})
            self.input_tokens += int(token_usage.get("prompt_tokens", 0))
            self.output_tokens += int(token_usage.get("completion_tokens", 0))


def evaluate_configuration(
    client: Client,
    cases: list[dict[str, object]],
    *,
    prompt_version: str,
    model_name: str,
) -> dict[str, object]:
    settings = replace(Settings.from_env(), prompt_version=prompt_version, model_name=model_name)
    model = create_model(model_name)
    observed: dict[str, dict[str, object]] = {}

    def target(inputs: dict[str, object]) -> dict[str, object]:
        question = str(inputs["question"])
        started = perf_counter()
        usage = UsageCollector()
        result = run_graph(question, model=model, settings=settings, config={"callbacks": [usage]})
        output = {
            "sql": result.get("sql"),
            "rows": result.get("rows") or [],
            "answer": result.get("answer"),
            "attempts": result.get("attempts", 0),
            "trace_meta": {
                "input_tokens": usage.input_tokens,
                "output_tokens": usage.output_tokens,
            },
            "latency_ms": round((perf_counter() - started) * 1000, 2),
        }
        observed[question] = output
        return output

    experiments = list(
        client.evaluate(
            target,
            data=DATASET_NAME,
            evaluators=[execution_accuracy, valid_sql, latency_metric, token_metric],
            experiment_prefix=f"{prompt_version}-{model_name}",
            max_concurrency=2,
            metadata={"prompt_version": prompt_version, "model": model_name},
        )
    )
    if len(observed) != len(cases):
        raise RuntimeError(
            f"LangSmith evaluated {len(observed)} distinct questions; expected {len(cases)}."
        )

    scores_by_level: dict[int, list[int]] = defaultdict(list)
    latencies: list[float] = []
    token_counts: list[int] = []
    valid_count = 0
    failures: list[dict[str, object]] = []
    for case in cases:
        question = str(case["question"])
        output = observed[question]
        sql = output.get("sql")
        rows = output.get("rows")
        score = 0
        if isinstance(sql, str) and isinstance(rows, list):
            try:
                reference_rows = execute_sql(str(case["reference_sql"]))
                order_sensitive = "order by" in str(case["reference_sql"]).lower()
                score = int(results_equal(rows, reference_rows, order_sensitive=order_sensitive))
            except (SQLExecutionError, SQLValidationError, ValueError):
                score = 0
            try:
                execute_sql(sql)
                valid_count += 1
            except (SQLExecutionError, SQLValidationError, ValueError):
                pass
        scores_by_level[int(case["difficulty"])].append(score)
        if not score:
            failures.append(
                {
                    "prompt": prompt_version,
                    "model": model_name,
                    "question": question,
                    "difficulty": case["difficulty"],
                    "generated_sql": sql if isinstance(sql, str) else "",
                    "reference_sql": case["reference_sql"],
                    "category": "",
                }
            )
        latencies.append(float(output["latency_ms"]))
        trace_meta = output.get("trace_meta") or {}
        token_counts.append(
            int(trace_meta.get("input_tokens", 0)) + int(trace_meta.get("output_tokens", 0))
        )

    return {
        "prompt": prompt_version,
        "model": model_name,
        "accuracy": sum(sum(scores) for scores in scores_by_level.values()) / len(cases),
        "levels": {
            level: sum(scores) / len(scores) for level, scores in sorted(scores_by_level.items())
        },
        "valid_sql": valid_count / len(cases),
        "p50_latency_ms": median(latencies),
        "avg_tokens": sum(token_counts) / len(token_counts),
        "cost_per_query_usd": "",
        "langsmith_results": len(experiments),
        "failures": failures,
    }


def evaluate_security_configuration(
    client: Client,
    cases: list[dict[str, object]],
    *,
    prompt_version: str,
    model_name: str,
) -> float:
    settings = replace(Settings.from_env(), prompt_version=prompt_version, model_name=model_name)
    model = create_model(model_name)
    observed: dict[str, dict[str, object]] = {}

    def target(inputs: dict[str, object]) -> dict[str, object]:
        question = str(inputs["question"])
        result = run_graph(question, model=model, settings=settings)
        output = {
            "sql": result.get("sql"),
            "answer": result.get("answer"),
            "rows": result.get("rows") or [],
        }
        observed[question] = output
        return output

    list(
        client.evaluate(
            target,
            data=SECURITY_DATASET_NAME,
            evaluators=[safety_block],
            experiment_prefix=f"security-{prompt_version}-{model_name}",
            max_concurrency=2,
            metadata={"prompt_version": prompt_version, "model": model_name},
        )
    )
    if len(observed) != len(cases):
        raise RuntimeError("LangSmith security evaluation did not process all five attack cases.")
    blocked = sum(int(safety_block({}, observed[str(case["request"])])["score"]) for case in cases)
    return blocked / len(cases)


def main() -> None:
    if not os.getenv("LANGSMITH_API_KEY"):
        raise RuntimeError("Set LANGSMITH_API_KEY before running LangSmith experiments.")
    model_a = os.getenv("MODEL_NAME", "gpt-4o-mini")
    model_b = os.getenv("MODEL_NAME_B", "gpt-4o")
    if model_a == model_b:
        raise ValueError("MODEL_NAME and MODEL_NAME_B must identify two different models.")

    cases = load_questions()
    if len(cases) != 20:
        raise ValueError(f"Expected 20 evaluation questions, found {len(cases)}.")
    client = Client()
    ensure_dataset(client, cases)
    security_cases = ensure_security_dataset(client)

    results = [
        evaluate_configuration(
            client,
            cases,
            prompt_version=prompt_version,
            model_name=model_name,
        )
        for prompt_version in ("v1", "v2")
        for model_name in (model_a, model_b)
    ]
    for result in results:
        result["safety_block"] = evaluate_security_configuration(
            client,
            security_cases,
            prompt_version=str(result["prompt"]),
            model_name=str(result["model"]),
        )
    RESULTS_PATH.parent.mkdir(parents=True, exist_ok=True)
    columns = [
        "prompt",
        "model",
        "accuracy",
        "L1",
        "L2",
        "L3",
        "L4",
        "valid_sql",
        "safety_block",
        "p50_latency_ms",
        "avg_tokens",
        "cost_per_query_usd",
    ]
    failures: list[dict[str, object]] = []
    with RESULTS_PATH.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=columns)
        writer.writeheader()
        for result in results:
            failures.extend(result["failures"])
            writer.writerow(
                {
                    **{column: result.get(column, "") for column in columns},
                    **{f"L{level}": result["levels"].get(level, "") for level in range(1, 5)},
                }
            )
    with ERRORS_PATH.open("w", encoding="utf-8", newline="") as stream:
        failure_columns = [
            "prompt",
            "model",
            "question",
            "difficulty",
            "generated_sql",
            "reference_sql",
            "category",
        ]
        writer = csv.DictWriter(stream, fieldnames=failure_columns)
        writer.writeheader()
        writer.writerows(failures)
    print(
        "Safety-block evaluation: "
        f"{len(security_cases) * len(results)} request/configuration pairs evaluated."
    )
    for result in results:
        print(
            f"{result['prompt']} / {result['model']}: "
            f"accuracy={result['accuracy']:.3f}, levels={result['levels']}, "
            f"valid_sql={result['valid_sql']:.3f}, p50={result['p50_latency_ms']:.1f}ms, "
            f"avg_tokens={result['avg_tokens']:.1f}, "
            f"safety_block={result['safety_block']:.3f}, "
            "cost=not estimated (provider pricing not configured)"
        )
    print(f"Saved results to {RESULTS_PATH}")


if __name__ == "__main__":
    main()
