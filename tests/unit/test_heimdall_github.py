"""Heimdall must resume the original GitHub investigation after a replay."""

import sqlite3

import pytest

from scripts.operations import github_bugs as intake


@pytest.fixture
def issue():
    return {
        "number": 7,
        "state": "open",
        "node_id": "issue-7",
        "labels": [{"name": "bug"}],
    }


def test_reconcile_with_remote_success_then_timeout_preserves_one_reply(issue):
    comments = []
    db = sqlite3.connect(":memory:")

    def publish(path, body):
        comments.append(
            {"body": body, "user": {"login": intake.ACTOR}, "html_url": "receipt"}
        )
        raise TimeoutError()

    with pytest.raises(TimeoutError):
        intake.respond(db, issue, "opened", "ack", "Investigating", comments, publish)
    assert (
        intake.respond(db, issue, "opened", "ack", "Investigating", comments, publish)
        == "receipt"
    )
    assert len(comments) == 1


def test_eligibility_with_type_label_and_unclassified_reports(issue):
    assert intake.is_bug(issue)
    assert intake.is_bug({**issue, "labels": [], "type": {"name": "Bug"}})
    assert not intake.is_bug({**issue, "labels": [], "type": None})


def test_reopened_episode_uses_latest_reopen_event():
    assert (
        intake.episode([{"event": "closed", "id": 2}, {"event": "reopened", "id": 3}])
        == "reopen-3"
    )


def test_existing_comment_with_foreign_author_does_not_suppress_ack(issue):
    db = sqlite3.connect(":memory:")
    comments = [
        {"body": intake.marker(issue, "opened", "ack"), "user": {"login": "outsider"}}
    ]
    send = lambda path, body: {"html_url": "new-receipt"}
    assert (
        intake.respond(db, issue, "opened", "ack", "Investigating", comments, send)
        == "new-receipt"
    )


def test_pending_attempt_with_unconfirmed_write_defers_resend(issue):
    db = sqlite3.connect(":memory:")

    def failed_send(path, body):
        raise TimeoutError()

    with pytest.raises(TimeoutError):
        intake.respond(db, issue, "opened", "ack", "Checking", [], failed_send)
    with pytest.raises(RuntimeError, match="pending"):
        intake.respond(db, issue, "opened", "ack", "Checking", [], failed_send)


def test_verified_update_with_restart_reuses_receipt_and_reopen_starts_new_episode(
    issue, tmp_path
):
    calls = []

    def send(path, body):
        calls.append(body)
        return {"html_url": f"receipt-{len(calls)}"}

    for cycle, expected in [
        ("opened", "receipt-1"),
        ("opened", "receipt-1"),
        ("reopen-3", "receipt-2"),
    ]:
        db = sqlite3.connect(tmp_path / "watch.sqlite3")
        try:
            assert (
                intake.respond(
                    db, issue, cycle, "verification", "Measured result", [], send
                )
                == expected
            )
        finally:
            db.close()
    assert len(calls) == 2


@pytest.mark.parametrize("login", ["petelind", "featurefactory-mimir-heimdall[bot]"])
def test_validate_responder_with_cloud_mode_requires_installation_actor(login, monkeypatch):
    monkeypatch.setattr(intake, "api", lambda path, *args: {"data": {"viewer": {"login": login}}}
                        if path == "graphql" else {"node_id": intake.REPO_ID})
    if login == "petelind":
        with pytest.raises(RuntimeError, match="identity"):
            intake.validate_responder(cloud=True)
    else:
        intake.validate_responder(cloud=True)


def test_respond_with_cloud_authored_receipt_recovers_after_ledger_loss(issue):
    with sqlite3.connect(":memory:") as db:
        comments = [{"html_url": "remote", "user": {"login": "featurefactory-mimir-heimdall[bot]"},
                     "body": intake.marker(issue, "opened", "ack")}]
        assert intake.respond(db, issue, "opened", "ack", "Checking", comments,
                              lambda *_: pytest.fail("Duplicate acknowledgement")) == "remote"
