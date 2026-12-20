from datetime import UTC, datetime, timedelta
import json
import pytest
from scripts.operations.urgent_alarm_history import disposition

AT = datetime(2026, 12, 19, 16, tzinfo=UTC)
NAME = "mimir-production-edge-5xx"


def change(stamp, old, new):
    return dict(
        Timestamp=stamp,
        AlarmName=NAME,
        HistoryData=json.dumps(
            {"oldState": {"stateValue": old}, "newState": {"stateValue": new}}
        ),
    )


OPEN = change(AT, "OK", "ALARM")
CLOSE = change(AT + timedelta(minutes=1), "ALARM", "OK")
KEY = f"{NAME}/{AT.isoformat()}/ALARM"


def test_disposition_with_independent_recurrence_preserves_first_pair():
    reopened = change(AT + timedelta(minutes=2), "OK", "ALARM")
    result = disposition(KEY, [reopened, CLOSE, OPEN])
    assert (
        result["episode_state"] == "alarm-cleared"
        and result["clearing"] == CLOSE["Timestamp"].isoformat()
    )


def test_disposition_with_missing_native_opening_refuses():
    with pytest.raises(ValueError):
        disposition(KEY, [CLOSE])


def test_disposition_with_unknown_state_between_alarm_and_ok_requires_investigation():
    unknown = change(AT + timedelta(seconds=20), "ALARM", "INSUFFICIENT_DATA")
    assert (
        disposition(KEY, [OPEN, unknown, CLOSE])["episode_state"] == "coverage-unknown"
    )


def test_disposition_with_recovery_alone_requires_original_opening():
    key = f"{NAME}/{CLOSE['Timestamp'].isoformat()}/OK"
    assert disposition(key, [CLOSE])["episode_state"] == "missing-opening"
    assert disposition(key, [OPEN, CLOSE])["opening"] == AT.isoformat()


def test_process_page_with_missing_history_investigates_other_cases_and_reports_failure():
    from unittest.mock import Mock
    from scripts.operations.urgent_alarm_history import process_page

    investigate_one = Mock(side_effect=[ValueError("history expired"), None])
    failures = process_page([{"id": KEY}, {"id": NAME + "/second/OK"}], investigate_one)
    assert investigate_one.call_count == 2
    assert failures == [KEY]
