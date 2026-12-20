from datetime import UTC, datetime
from unittest.mock import Mock
import pytest
from scripts.operations.bug_dispatch import dispatch_case

NOW = datetime(2026, 12, 20, tzinfo=UTC)
CASE = dict(
    id="issue-episode:17:opened",
    subject="17",
    cycle="opened",
    tracker_node="I_17",
    disposition="investigate",
    lane="engineering",
    kind="issue-episode",
)


@pytest.mark.parametrize(
    "change",
    [
        {"lane": "ordinary"},
        {"disposition": "closed"},
        {"disposition": "classify"},
        {"id": "issue-episode:99:opened"},
        {"kind": "issue"},
    ],
)
def test_dispatch_case_with_ineligible_case_skips_build(change):
    cb = Mock()
    assert not dispatch_case(Mock(), cb, CASE | change, NOW)
    cb.start_build.assert_not_called()


def test_dispatch_case_with_open_bug_uses_installed_build_and_records_attempt():
    cb, table = Mock(), Mock()
    cb.start_build.return_value = {"build": {"id": "mimir-heimdall-engineering:123"}}
    assert dispatch_case(table, cb, CASE, NOW)
    args = cb.start_build.call_args.kwargs
    assert (
        args["projectName"] == "mimir-heimdall-engineering"
        and "buildspecOverride" not in args
    )
    assert {r["name"]: r["value"] for r in args["environmentVariablesOverride"]} == {
        "HEIMDALL_CASE": CASE["id"],
        "HEIMDALL_TASK": "issue-investigation",
    }
    assert table.update_item.called


@pytest.mark.parametrize(
    "state,total,expected",
    [
        ("needs-investigation", 1, True),
        ("needs-investigation", 3, False),
        ("candidate-awaiting-verification", 1, True),
        ("verified-merged-regression", 1, False),
    ],
)
def test_dispatch_case_after_unsuccessful_investigation_bounds_fresh_attempts(
    state, total, expected
):
    cb, table = Mock(), Mock()
    cb.batch_get_builds.side_effect = lambda ids: {
        "builds": [{"buildStatus": "FAILED" if ids == ["verify"] else "SUCCEEDED"}]
    }
    cb.start_build.return_value = {"build": {"id": "fresh"}}
    row = CASE | {
        "engineering_dispatch": {"build": "initial", "attempt": total, "at": 0},
        "cloud_investigation": {"build": "initial", "state": state, "version": "v1"},
        "verification_dispatch": {
            "build": "verify",
            "candidate": "v1",
            "attempt": 2,
            "at": 0,
        },
    }
    assert dispatch_case(table, cb, row, NOW) is expected
