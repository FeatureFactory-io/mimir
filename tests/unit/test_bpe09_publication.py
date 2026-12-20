import pytest
from scripts.operations.bpe09_publication import require_green


def test_require_green_with_a_failed_suite_rejects_publication():
    record=dict(state="blocked",full_exit=1,ui=True,e2e_exit=0)
    with pytest.raises(ValueError):
        require_green(record,"issue-episode:306:opened","build")


def test_require_green_with_missing_ui_evidence_rejects_publication():
    record=dict(case="episode",build="build",state="awaiting-integration-review",red="2026-12-20T18:00:00Z",
                green="2026-12-20T18:01:00Z",full_exit=0,ui=True,source="a"*40,nodes=["node"])
    with pytest.raises(ValueError):
        require_green(record,"episode","build")
    record["e2e_exit"]=0
    require_green(record,"episode","build")
