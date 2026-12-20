import pytest
from scripts.operations.engineering_qualification import task

CASE={"id":"issue-episode:203:opened","subject":"203","lane":"engineering","tracker_node":"I_test"}
PR={"number":204,"merged":True,"base":{"ref":"main","repo":{"id":1067951860}},"merge_commit_sha":"a"*40}
NODE="tests/integration/test_pip_lifecycle.py::test_submit_with_duplicate_workflow_rolls_back_and_accepts_corrected_draft"


def test_task_with_pending_original_and_merged_fix_preserves_regression():
    value=task(CASE,PR,NODE)
    assert value["case"]==CASE["id"] and value["test"]==NODE and value["revision"]=="a"*40


@pytest.mark.parametrize("node",["-k test","tests/../outside.py::test_any","tests/x.py;cmd::test_x","setup.py::test_x"])
def test_task_with_unbound_test_rejects(node):
    with pytest.raises(ValueError):task(CASE,PR,node)


def test_task_with_unmerged_pull_request_rejects():
    with pytest.raises(ValueError):task(CASE,{**PR,"merged":False},NODE)


def test_engineering_project_with_trusted_source_pins_qualification_runtime():
    from pathlib import Path
    spec=Path("infra/operations/engineering-child.yaml").read_text()
    assert "Name: HEIMDALL_REVISION, Value: !Ref SourceRevision" in spec
    assert "nodejs: 22" in spec
