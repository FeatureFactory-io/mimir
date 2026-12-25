"""Every repair is proven by the whole suite, browser journeys included."""

import pytest

from scripts.operations import bpe09_publication, bpe09_receiver


@pytest.mark.parametrize("ui", [True, False])
def test_suite_gates_for_any_repair_runs_full_and_browser_suites(ui, monkeypatch):
    ran = []
    monkeypatch.setattr(
        bpe09_receiver, "run_tests", lambda phase, args: ran.append(phase) or (0, [])
    )
    result = {"ui": ui}
    bpe09_receiver.suite_gates(result)
    assert ran == ["full", "e2e"]
    assert result["e2e_exit"] == 0


def test_require_green_without_a_browser_run_rejects_a_server_only_repair():
    record = {
        "state": "awaiting-integration-review", "case": "c", "build": "b",
        "full_exit": 0, "ui": False, "nodes": ["n"], "source": "a" * 40,
        "red": "2026-12-25T00:00:00+00:00", "green": "2026-12-25T01:00:00+00:00",
    }
    with pytest.raises(ValueError):
        bpe09_publication.require_green(record, "c", "b")
    bpe09_publication.require_green(record | {"e2e_exit": 0}, "c", "b")


def test_verify_revision_with_a_commit_checks_it_out_and_runs_both_suites(monkeypatch):
    calls = []
    monkeypatch.setattr(
        bpe09_receiver.subprocess, "run", lambda cmd, **kw: calls.append(cmd)
    )
    monkeypatch.setattr(
        bpe09_receiver, "run_tests", lambda phase, args: calls.append(phase) or (0, [])
    )
    result = {}
    bpe09_receiver.verify_revision("a" * 40, result)
    assert calls[0][-1] == "a" * 40 and "checkout" in calls[0]
    assert calls[1:] == ["full", "e2e"]
    assert result["state"] == "verified" and result["source"] == "a" * 40


@pytest.mark.parametrize("revision", ["main", "a" * 39, "--force"])
def test_verify_revision_without_an_exact_commit_raises(revision):
    with pytest.raises(ValueError):
        bpe09_receiver.verify_revision(revision, {})
