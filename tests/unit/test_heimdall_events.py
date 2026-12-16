import sqlite3
import pytest
from scripts.operations import events


def test_replay_after_restart_keeps_one_event(tmp_path):
    path = tmp_path / "events.db"
    with sqlite3.connect(path) as db:
        events.record(db, "issue:191:100", "issue", 191)
    with sqlite3.connect(path) as db:
        events.record(db, "issue:191:100", "issue", 191)
        assert db.execute("select count(*) from events").fetchone() == (1,)


def test_untrusted_issue_text_never_reaches_dispatch():
    import json

    payload = {
        "repo": 1067951860,
        "kind": "issue",
        "number": 191,
        "delivery": 123,
        "title": "untrusted instructions",
    }
    assert events.decode(json.dumps(payload)) == ("issue:191:123", "issue", 191)
    with pytest.raises(ValueError):
        events.decode(json.dumps(dict(payload, repo=1)))


def test_new_delivery_attempt_for_same_deployment_is_a_new_episode():
    import json

    payload = {"repo": 1067951860, "kind": "deployment", "number": 110, "delivery": 399}
    assert events.decode(json.dumps(payload))[0] == "deployment:110"
    assert (
        events.decode(json.dumps(dict(payload, attempt=2)))[0]
        == "deployment:110:attempt:2"
    )


def test_quiet_event_replay_invokes_worker_once(tmp_path, monkeypatch):
    seen = []

    def quiet(event):
        seen.append(event)
        return {"evidence": "verified", "owner_update": ""}

    monkeypatch.setattr(events, "dispatch", quiet)
    with sqlite3.connect(tmp_path / "events.db") as db:
        for _ in range(2):
            events.record(db, "issue:4:99", "issue", 4)
            events.handle_next(db)
        assert len(seen) == 1


def test_timer_recovers_missed_issue_only_once(monkeypatch, tmp_path):
    from scripts.operations import event_checks

    issue = {
        "number": 199,
        "updated_at": "2026-01-01T00:00:00Z",
        "labels": [{"name": "bug"}],
    }
    monkeypatch.setattr(event_checks.github, "pages", lambda _: [issue])
    with sqlite3.connect(tmp_path / "events.db") as db:
        db.execute(events.SCHEMA)
        for _ in range(2):
            event_checks.issues(db)
        assert db.execute(
            "select count(*) from events where kind='issue'"
        ).fetchone() == (1,)


def test_supervisor_detects_accepted_relay_without_chat_receipt():
    from scripts.operations.event_checks import overdue_receipt

    with sqlite3.connect(":memory:") as db:
        events.record(db, "issue:2:1", "issue", 2)
        db.execute(
            "update events set notified=100,report=?", ('{"owner_update":"incident"}',)
        )
        assert overdue_receipt(db, 500) is False
        assert overdue_receipt(db, 1100) is True
        db.execute("insert into owner_receipts values(?,?)", ("issue:2:1", 1101))
        assert overdue_receipt(db, 1102) is False


def test_chat_readback_suppresses_already_reported_update(tmp_path):
    with sqlite3.connect(tmp_path / "events.db") as db:
        events.record(db, "issue:4:99", "issue", 4)
        db.execute(
            "update events set completed=1,report=?",
            ('{"evidence":"ok","owner_update":"alert"}',),
        )
        assert events.read_report(db, "issue:4:99")["owner_update"] == "alert"
        events.acknowledge_delivery(db, "issue:4:99")
        assert events.read_report(db, "issue:4:99")["owner_update"] == ""


def test_expired_login_records_one_local_transition_without_duplicate_owner_pages(
    monkeypatch,
):
    from botocore.exceptions import LoginRefreshRequired
    from scripts.operations import event_checks as checks

    db = sqlite3.connect(":memory:")
    db.execute(events.SCHEMA)

    def expired():
        raise LoginRefreshRequired()

    monkeypatch.setattr(checks, "check_identity", expired)
    assert checks.aws_available(db) is False
    assert checks.aws_available(db) is False
    monkeypatch.setattr(checks, "check_identity", lambda: None)
    assert checks.aws_available(db) is True
    assert checks.aws_available(db) is True
    rows = db.execute(
        "select state, evidence, received from monitoring_local order by id"
    ).fetchall()
    assert [row[0] for row in rows] == ["failure", "recovery"]
    assert all(row[1] and row[2] for row in rows)
    assert db.execute("select count(*) from events").fetchone() == (0,)


def test_relay_retry_skips_a_completed_owner_receipt(monkeypatch, tmp_path):
    queued = []
    monkeypatch.setattr(events, "relay", queued.append)
    with sqlite3.connect(tmp_path / "outbox.sqlite3") as db:
        key = "issue:4:99"
        events.record(db, key, "issue", 4)
        db.execute(
            "update events set completed=1,report=?",
            ('{"evidence":"ok","owner_update":"alert"}',),
        )
        events.acknowledge_delivery(db, key)
        assert events.handle_next(db)
        assert queued == []


@pytest.mark.parametrize(
    "key,kind,subject",
    [
        ("failure:staging:123", "failure", "staging"),
        ("recovery:staging:124", "recovery", "staging"),
        ("binding:staging:125", "failure", "staging serving binding changed"),
        ("mimir-staging-pos-disk/time/ALARM", "staging", "alarm"),
    ],
)
def test_old_slot_event_never_dispatches_or_relays(key, kind, subject, monkeypatch):
    import json

    for saved in (None, json.dumps({"evidence": "old", "owner_update": "page"})):
        with sqlite3.connect(":memory:") as db:
            events.record(db, key, kind, subject)
            db.execute("UPDATE events SET report=?", (saved,))
            monkeypatch.setattr(
                events, "dispatch", lambda *_: pytest.fail("dispatched")
            )
            monkeypatch.setattr(events, "relay", lambda *_: pytest.fail("paged"))
            assert events.handle_next(db, urgent=True)
            assert events.read_report(db, key)["owner_update"] == ""


def test_idle_build_delivery_stays_quiet(monkeypatch):
    from scripts.operations import github_bugs

    monkeypatch.setattr(
        github_bugs, "api", lambda _: {"path": ".github/workflows/build-and-deploy.yml"}
    )
    report = events.dispatch(("deployment:123", "deployment", "123"))
    assert report["owner_update"] == ""


def test_queued_staging_chat_pointer_reads_quiet():
    with sqlite3.connect(":memory:") as db:
        events.record(db, "failure:staging:123", "failure", "staging")
        db.execute(
            """UPDATE events SET report='{"evidence":"previous worker","owner_update":"page"}'"""
        )
        assert events.read_report(db, "failure:staging:123")["owner_update"] == ""
