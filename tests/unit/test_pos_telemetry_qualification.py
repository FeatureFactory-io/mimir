"""Source checks for the disposable POS telemetry collector."""

import pytest

from scripts.operations.pos.telemetry_qualification import uptime_seconds


@pytest.mark.parametrize("output,expected", [("130.02 263.01\n", 130.02), ("1 0", 1)])
def test_uptime_seconds_with_genuine_kernel_response_returns_uptime(output, expected):
    assert uptime_seconds(output) == expected


@pytest.mark.parametrize("output", ["", "-1 1", "nan 3", "1", "0 1"])
def test_uptime_seconds_with_invalid_response_rejects_heartbeat(output):
    with pytest.raises(ValueError):
        uptime_seconds(output)


def test_source_context_stops_the_collector_after_a_real_publication(monkeypatch):
    from scripts.operations.pos import telemetry_qualification as drill

    calls = []
    monkeypatch.setattr(drill, "heartbeat", lambda session, dims: calls.append(dims))
    with drill.Source([{"Name": "Qualification", "Value": "test"}]) as collector:
        assert collector.thread.is_alive()
        assert calls == [collector.dimensions]
    assert not collector.thread.is_alive()


def test_source_context_with_failed_collection_does_not_report_health(monkeypatch):
    from scripts.operations.pos import telemetry_qualification as drill

    def fail(session, dims):
        raise ValueError("missing data")

    monkeypatch.setattr(drill, "heartbeat", fail)
    with pytest.raises(RuntimeError, match="collector failed"), drill.Source([]):
        pytest.fail("Context entered without successful data")
