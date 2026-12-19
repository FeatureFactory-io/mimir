"""PIP retries preserve the submitter's exact provider-side changes."""
import pytest

from scripts.operations import cloud_pip


def test_pending_with_exact_applied_prefix_resumes_next_change():
    wanted = [{"change_type":"ALTER","entity_type":"Activity","target_id":725,"content":"A"},
              {"change_type":"ALTER","entity_type":"Activity","target_id":739,"content":"B"}]
    assert cloud_pip.pending_changes([wanted[0] | {"id":1}], wanted) == wanted[1:]
    with pytest.raises(ValueError):
        cloud_pip.pending_changes([wanted[1]], wanted)


def test_proposal_with_different_release_refuses_before_publishing():
    with pytest.raises(ValueError):
        cloud_pip.ensure_release({"id":3,"version":"126.0","status":"released"}, "125.0")
