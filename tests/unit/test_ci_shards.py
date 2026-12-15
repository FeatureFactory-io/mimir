"""Regression checks for the four release CI partitions."""

from tests.support.ci_shards import assign_shards


def test_assign_shards_with_new_and_removed_files_covers_current_collection() -> None:
    """Every current module has one owner, including modules without timings."""
    counts = {"a": 1, "b": 1, "c": 1, "d": 1, "new": 2}
    timings = {"a": 800, "b": 400, "c": 300, "d": 200, "removed": 900}
    plan = assign_shards(counts, timings)
    assert set(plan) == set(counts)
    assert set(plan.values()) == {1, 2, 3, 4}
    assert plan == assign_shards(dict(reversed(counts.items())), timings)


def test_assign_shards_with_skewed_weights_balances_measured_time() -> None:
    """A long module can occupy one runner by itself."""
    weights = dict(zip("abcdefg", (6, 4, 3, 3, 3, 3, 2), strict=True))
    plan = assign_shards(dict.fromkeys(weights, 1), weights)
    assert [sum(weights[k] for k in weights if plan[k] == i) for i in range(1, 5)] == [6] * 4
