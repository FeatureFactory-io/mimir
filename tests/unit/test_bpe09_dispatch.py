"""BPE-09 dispatcher resume and serving-verification custody."""

from unittest.mock import Mock

from scripts.operations.bpe09_dispatch import reconcile

REVISION = "a" * 40
BUILD = "mimir-bpe09-receiver:aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"


def _row(state: str, **handoff: object) -> dict:
    payload = {
        "activity": "BPE-09",
        "state": state,
        "issue_url": "https://github.com/FeatureFactory-io/mimir/issues/302",
    }
    payload.update(handoff)
    return {
        "id": "issue-episode:302:opened",
        "subject": "302",
        "cycle": "opened",
        "kind": "issue-episode",
        "lane": "engineering",
        "disposition": "investigate",
        "tracker_node": "I_302",
        "bpe09_comment": 11,
        "bpe09_handoff": payload,
    }


def _tracker() -> Mock:
    tracker = Mock()
    tracker.pages.return_value = []
    tracker.comment.return_value = 99
    return tracker


def test_reconcile_with_deferred_proof_case_resumes_original_episode() -> None:
    table, tracker, aws = Mock(), _tracker(), Mock()
    row = _row("deferred-proof-case-replaced")
    reconcile(aws, table, tracker, row)
    values = table.update_item.call_args.kwargs["ExpressionAttributeValues"]
    assert values[":s"] == "awaiting-receiver"
    assert table.update_item.call_args.kwargs["Key"] == {"id": row["id"]}
    aws.client.assert_not_called()


def test_reconcile_with_prior_evidence_does_not_start_fresh_repair(monkeypatch) -> None:
    table, tracker, aws = Mock(), _tracker(), Mock()
    row = _row("prior-evidence-review")
    row["id"] = "issue-episode:203:opened"
    row["subject"] = "203"
    row["engineering_qualification"] = {"build": "qualified"}
    monkeypatch.setattr(
        "scripts.operations.bpe09_dispatch.reconcile_serving",
        lambda *args, **kwargs: None,
    )
    reconcile(aws, table, tracker, row)
    started = [
        call
        for call in aws.client.call_args_list
        if call.args and call.args[0] == "stepfunctions"
    ]
    assert started == []


def test_reconcile_with_blocked_same_revision_stays_parked(monkeypatch) -> None:
    table, tracker, aws = Mock(), _tracker(), Mock()
    row = _row("blocked", build_id=BUILD, retry_revision=REVISION)
    monkeypatch.setenv("RECEIVER_REVISION", REVISION)
    reconcile(aws, table, tracker, row)
    table.update_item.assert_not_called()
    aws.client.assert_not_called()


def test_reconcile_with_awaiting_serving_health_alone_does_not_close(monkeypatch) -> None:
    table, tracker, aws = Mock(), _tracker(), Mock()
    row = _row("awaiting-serving-verification")
    monkeypatch.setattr(
        "scripts.operations.bpe09_serving.observe_serving",
        lambda: {"revision": "v0.0.88", "status": "healthy", "database": "ok"},
    )
    monkeypatch.setattr(
        "scripts.operations.bpe09_serving.serving_contains_required_commit",
        lambda *_args, **_kwargs: False,
    )
    monkeypatch.setattr(
        "scripts.operations.bpe09_serving.capture_serving_journey",
        lambda *_args, **_kwargs: {},
    )
    reconcile(aws, table, tracker, row)
    states = [
        call.kwargs["ExpressionAttributeValues"].get(":s")
        for call in table.update_item.call_args_list
        if "ExpressionAttributeValues" in call.kwargs
    ]
    assert "verified-serving" not in states
    assert "closed" not in states
