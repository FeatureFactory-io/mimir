from unittest.mock import Mock
import pytest
from scripts.operations import queued_listener as watcher


def test_complete_state_with_transient_count_mismatch_rechecks_provider():
    read=Mock(side_effect=[{"total_count":1,"workflow_runs":[]},{"total_count":0,"workflow_runs":[]}])
    assert watcher.complete_state("queued","mimir-cutover-qual-2","grant",read)==[]
    assert read.call_count==2 and "branch=mimir-cutover-qual-2" in read.call_args.args[0]


def test_complete_state_with_repeated_incomplete_read_refuses_recovery():
    with pytest.raises(ValueError,match="queued"):
        watcher.complete_state("queued","mimir-cutover-qual-2","grant",Mock(return_value={"total_count":2,"workflow_runs":[]}))


def test_complete_state_with_competing_run_preserves_it_for_exclusion():
    run={"id":123,"head_branch":"mimir-cutover-709a61b6","status":"pending"}
    read=Mock(return_value={"total_count":1,"workflow_runs":[run]})
    assert watcher.complete_state("pending",run["head_branch"],"grant",read)==[run]
