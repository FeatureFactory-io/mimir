from datetime import UTC,datetime,timedelta
from scripts.operations.cloud_issue_catchup import missed_key

NOW=datetime(2026,12,20,1,tzinfo=UTC)
ISSUE={"number":203,"state":"open","updated_at":(NOW-timedelta(minutes=3)).isoformat()}


def test_missed_key_with_unobserved_open_update_recovers_original_provider_timestamp():
    key=missed_key(ISSUE,0,NOW)
    assert key=="issue:203:catchup:"+str(int(datetime.fromisoformat(ISSUE["updated_at"]).timestamp()))


def test_missed_key_with_recent_native_event_waits_for_original():
    assert missed_key({**ISSUE,"updated_at":NOW.isoformat()},0,NOW) is None


def test_missed_key_with_existing_coverage_or_pull_request_stays_quiet():
    assert missed_key(ISSUE,NOW.timestamp(),NOW) is None
    assert missed_key({**ISSUE,"pull_request":{}},0,NOW) is None


def test_missed_key_with_known_closed_issue_in_same_second_requires_terminal_observation():
    closed = {**ISSUE, "state": "closed", "closed_at": ISSUE["updated_at"]}
    timestamp = datetime.fromisoformat(closed["closed_at"]).timestamp()
    assert missed_key(closed, timestamp, NOW) == f"issue:203:catchup:closed:{int(timestamp)}"


def test_missed_key_with_unenrolled_historical_closed_issue_skips():
    closed = {**ISSUE, "state": "closed", "closed_at": ISSUE["updated_at"]}
    assert missed_key(closed, 0, NOW) is None


def test_pages_with_all_states_preserves_filter_on_each_github_page():
    from unittest.mock import Mock
    from scripts.operations.cloud_issue_intake import Tracker
    tracker = Tracker.__new__(Tracker)
    tracker._read = Mock(side_effect=[[{} for _ in range(100)], []])
    assert len(tracker.pages("issues", state="all")) == 100
    assert [call.args[0].split("?")[1] for call in tracker._read.call_args_list] == [
        "state=all&per_page=100&page=1",
        "state=all&per_page=100&page=2",
    ]
