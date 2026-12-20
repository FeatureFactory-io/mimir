import pytest

from scripts.operations.bpe09_release import approved_tag


def test_approved_tag_with_original_issue_and_reviewed_candidate_returns_release():
    assert approved_tag({"issue":306,"tag":"v0.0.90","owner":"release-operator","expires":"2027-01-01T00:00:00+00:00"},306,0)=="v0.0.90"


@pytest.mark.parametrize("change", [{"issue":307},{"tag":"main"},{"expires":"2020-01-01T00:00:00+00:00"}])
def test_approved_tag_with_different_issue_or_expired_grant_rejects(change):
    grant=dict(issue=306,tag="v0.0.90",owner="release-operator",expires="2027-01-01T00:00:00+00:00") | change
    with pytest.raises(ValueError):
        approved_tag(grant,306,1790000000)
