from datetime import UTC, datetime, timedelta

from scripts.operations.oan_incident import recovered_windows


def test_recovered_windows_with_incomplete_or_repeated_periods_returns_false():
    start = datetime(2026, 1, 1, tzinfo=UTC)
    first = {"Timestamp": start, "Maximum": 1}
    check = lambda points: recovered_windows(
        points, start, 60, 2, "Maximum", 1, "LessThanThreshold"
    )
    assert not check([first, first])
    assert not check([first, dict(first, Timestamp=start + timedelta(seconds=120))])
    assert not check(
        [first, dict(first, Timestamp=start + timedelta(seconds=60), Maximum=0)]
    )
    assert check([first, dict(first, Timestamp=start + timedelta(seconds=60))])


def test_recovered_windows_with_partial_final_period_rejects_incomplete_metric():
    from scripts.operations.oan_incident import complete_points

    start = datetime(2026, 1, 1, tzinfo=UTC)
    points = [{"Timestamp": start}, {"Timestamp": start + timedelta(seconds=60)}]
    assert complete_points(points, start + timedelta(seconds=90), 60) == points[:1]
