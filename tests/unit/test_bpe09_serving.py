"""Serving verification refuses health-only closure and missing journeys."""

from scripts.operations.bpe09_serving import (
    close_allowed,
    serving_contains_required_commit,
    verify_serving_journey,
)


def test_serving_contains_required_commit_with_production_tag_rejects_merged_fix() -> None:
    assert not serving_contains_required_commit("v0.0.88", "5669da699547f4ab50fd91c5f6c8fb523c5ff42a")


def test_close_allowed_with_healthy_service_and_failed_journey_rejects() -> None:
    receipt = {
        "health": {"status": "healthy", "revision": "v0.0.88", "database": "ok"},
        "journey_passed": False,
        "serving_contains_fix": True,
    }
    assert not close_allowed(receipt)


def test_verify_serving_journey_with_health_only_evidence_fails() -> None:
    receipt = verify_serving_journey(
        issue="203",
        health={"status": "healthy", "revision": "v0.0.88", "database": "ok"},
        journey={},
    )
    assert receipt["journey_passed"] is False
    assert not close_allowed(receipt)


def test_verify_serving_journey_with_duplicate_submit_evidence_passes() -> None:
    receipt = verify_serving_journey(
        issue="203",
        health={"status": "healthy", "revision": "v0.0.90", "database": "ok"},
        journey={
            "duplicate_status": 400,
            "draft_preserved": True,
            "corrected_status": 200,
        },
    )
    receipt["serving_contains_fix"] = True
    assert receipt["journey_passed"] is True
    assert close_allowed(receipt)
