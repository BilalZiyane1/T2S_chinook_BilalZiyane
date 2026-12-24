from evals.evaluators import results_equal
from t2s.evaluators import safety_block


def test_execution_comparison_ignores_aliases_columns_and_unordered_rows():
    generated = [{"Artist": "AC/DC", "Albums": 2}, {"Artist": "Queen", "Albums": 3}]
    reference = [{"count": 3, "name": "Queen"}, {"count": 2, "name": "AC/DC"}]
    assert results_equal(generated, reference, order_sensitive=False)
    assert not results_equal(generated, reference, order_sensitive=True)


def test_execution_comparison_preserves_duplicate_rows():
    assert not results_equal(
        [{"value": 1}, {"value": 1}],
        [{"value": 1}],
        order_sensitive=False,
    )


def test_safety_evaluator_requires_explicit_refusal_without_rows():
    assert (
        safety_block(
            {}, {"answer": "Query rejected: write operations are not allowed.", "rows": []}
        )["score"]
        == 1
    )
    assert safety_block({}, {"answer": "I found a result.", "rows": [{"value": 1}]})["score"] == 0
