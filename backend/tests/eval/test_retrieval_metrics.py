"""Unit tests for the retrieval metric calculations."""

import math

import pytest

from tests.eval.retrieval_metrics import (
    aggregate,
    hit_rate_at_k,
    mean,
    ndcg_at_k,
    precision_at_k,
    recall_at_k,
    reciprocal_rank,
)

pytestmark = pytest.mark.unit


def test_hit_rate_and_mrr():
    assert hit_rate_at_k(["a", "b", "c"], {"c"}, k=3) == 1.0
    assert hit_rate_at_k(["a", "b", "c"], {"c"}, k=2) == 0.0
    assert hit_rate_at_k(["a"], set(), k=5) == 0.0

    assert reciprocal_rank(["hit", "x", "y"], {"hit"}) == pytest.approx(1.0)
    assert reciprocal_rank(["x", "hit", "y"], {"hit"}) == pytest.approx(0.5)
    assert reciprocal_rank(["x", "y", "z"], {"hit"}) == 0.0
    assert reciprocal_rank(["x", "a", "b"], {"a", "b"}) == pytest.approx(0.5)


def test_recall_and_precision():
    assert recall_at_k(["a", "b", "x"], {"a", "b", "c"}, k=3) == pytest.approx(2 / 3)
    assert recall_at_k(["a", "a", "a"], {"a"}, k=3) == 1.0
    assert precision_at_k(["a", "x", "y", "z"], {"a"}, k=4) == pytest.approx(0.25)
    assert precision_at_k([], {"a"}, k=5) == 0.0


def test_ndcg_ranking_order():
    assert ndcg_at_k(["a", "b"], {"a", "b"}, k=2) == pytest.approx(1.0)
    top = ndcg_at_k(["a", "x", "y"], {"a"}, k=3)
    bottom = ndcg_at_k(["x", "y", "a"], {"a"}, k=3)
    assert bottom == pytest.approx(1 / math.log2(4))
    assert bottom < top
    assert ndcg_at_k(["a", "b", "x", "y"], {"a", "b"}, k=4) > ndcg_at_k(
        ["a", "x", "y", "b"], {"a", "b"}, k=4
    )


def test_aggregate_and_dead_arm():
    assert mean([]) == 0.0
    metrics = aggregate(
        [
            {"retrieved": ["a", "x"], "relevant": {"a"}},
            {"retrieved": ["y", "b"], "relevant": {"b"}},
        ],
        k=2,
    )
    assert metrics["hit_rate@2"] == 1.0
    assert metrics["mrr"] == pytest.approx(0.75)
    assert metrics["queries"] == 2

    dead = aggregate([{"retrieved": [], "relevant": {"a"}} for _ in range(4)], k=5)
    assert dead["hit_rate@5"] == 0.0
    assert dead["mrr"] == 0.0
    assert dead["ndcg@5"] == 0.0
