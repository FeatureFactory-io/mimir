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
