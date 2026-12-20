from datetime import datetime
import pytest
from scripts.operations.cloud_issue_episode import snapshot

ISSUE={"number":203,"node_id":"I_example","state":"open","repository_url":"https://api.github.com/repos/FeatureFactory-io/mimir",
       "updated_at":"2026-12-20T00:00:00Z","labels":[{"name":"bug"}]}
WAKE=datetime.fromisoformat("2026-12-19T20:00:00Z")
EVENTS=[{"event":"reopened","id":441,"created_at":"2026-12-19T19:00:00Z"}]
MARKER="<!-- heimdall:R_kgDOP6em9A:I_example:reopen-441:ack -->"


def test_snapshot_with_reopened_bug_recovers_only_original_owner_ack():
    comments=[{"user":{"login":name},"body":MARKER,"id":i} for i,name in enumerate(["random","petelind"],start=1)]
    result=snapshot(203,ISSUE,EVENTS,comments,WAKE)
    assert result["id"]=="issue-episode:203:reopen-441"
    assert result["owner_actions"]=={"ack":2} and result["disposition"]=="investigate"


def test_snapshot_with_wake_prior_to_reopening_keeps_historical_identity():
    result=snapshot(203,ISSUE,EVENTS,[],datetime.fromisoformat("2026-12-19T18:00:00Z"))
    assert result["id"]=="issue-episode:203:opened" and result["disposition"]=="superseded"


def test_snapshot_with_wrong_issue_fails():
    with pytest.raises(ValueError): snapshot(200,ISSUE,EVENTS,[],WAKE)
