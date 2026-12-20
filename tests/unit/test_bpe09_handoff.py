from unittest.mock import Mock

import pytest

from scripts.operations.bpe09_handoff import request_handoff

CASE = dict(
    id="issue-episode:7:opened",
    subject="7",
    cycle="opened",
    lane="engineering",
    disposition="investigate",
    kind="issue-episode",
    tracker_node="I_7",
)


@pytest.mark.parametrize(
    "changes",
    [
        {"disposition": "closed"},
        {"kind": "issue"},
        {"lane": "ordinary"},
        {"id": "issue-episode:8:opened"},
        {"bpe09_handoff": {"state": "requested"}},
    ],
)
def test_request_handoff_with_ineligible_case_skips_write(changes):
    table = Mock()
    assert not request_handoff(table, CASE | changes)
    table.update_item.assert_not_called()


def test_request_handoff_with_open_bug_preserves_original_issue_and_records_pending_receiver():
    table = Mock()
    assert request_handoff(table, CASE)
    call = table.update_item.call_args.kwargs
    receipt = call["ExpressionAttributeValues"][":request"]
    assert (receipt["activity_id"], receipt["state"], receipt["issue_url"]) == (
        203,
        "awaiting-receiver",
        "https://github.com/FeatureFactory-io/mimir/issues/7",
    )
    assert "attribute_not_exists(bpe09_handoff)" in call["ConditionExpression"]


def test_publish_request_with_sev1_skips_ordinary_dispatch():
    from scripts.operations.bpe09_handoff import publish_request

    tracker = Mock()
    issue = dict(
        number=7,
        node_id="I_7",
        repository_url="https://api.github.com/repos/FeatureFactory-io/mimir",
        state="open",
        labels=[{"name": "bug"}, {"name": "sev1"}],
        updated_at="2026-12-20T00:00:00Z",
    )
    tracker.observe.return_value = issue, [], []
    assert publish_request(tracker, CASE) is None
    tracker.comment.assert_not_called()


def test_publish_request_with_existing_app_receipt_resumes_without_reposting():
    from scripts.operations.bpe09_handoff import publish_request
    from scripts.operations.github_bugs import CLOUD_ACTOR, marker

    tracker = Mock()
    issue = dict(
        number=7,
        node_id="I_7",
        repository_url="https://api.github.com/repos/FeatureFactory-io/mimir",
        state="open",
        labels=[{"name": "bug"}],
        updated_at="2026-12-20T00:00:00Z",
    )
    tracker.observe.return_value = (
        issue,
        [],
        [
            {
                "id": 31,
                "user": {"login": CLOUD_ACTOR},
                "body": marker(issue, "opened", "bpe09-request"),
            }
        ],
    )
    assert publish_request(tracker, CASE) == 31
    tracker.comment.assert_not_called()
