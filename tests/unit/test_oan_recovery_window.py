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
