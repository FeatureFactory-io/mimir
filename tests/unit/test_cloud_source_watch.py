from datetime import UTC, datetime, timedelta

import pytest

from scripts.operations.cloud_source_watch import original_notice, promotion

NOW = datetime(2026, 12, 20, 1, tzinfo=UTC)
RUN = dict(
    id=600,
    run_attempt=1,
    repository={"id": 1067951860},
    updated_at=NOW.isoformat(),
    path=".github/workflows/promote.yml",
    status="completed",
    conclusion="success",
)


def test_promotion_with_newer_completed_run_preserves_attempt_id():
    assert promotion(RUN | {"run_attempt": 2}) == "deployment:600:attempt:2"


def test_promotion_with_prior_baseline_or_unfinished_run_skips():
    assert (
        promotion(RUN | {"id": 49606355594, "updated_at": "2026-12-15T17:47:29Z"})
        is None
    )
    assert promotion(RUN | {"status": "in_progress"}) is None
    assert promotion(RUN | {"updated_at": "2026-12-14T17:00:00Z"}) is None


def test_promotion_with_wrong_repository_refuses():
    with pytest.raises(ValueError):
        promotion(RUN | {"repository": {"id": 9}})


def test_original_notice_with_old_and_current_events_replays_only_current_original():
    body = b"<rss><channel><item><pubDate>Sat, 19 Dec 2026 06:00:00 GMT</pubDate></item><item><pubDate>Mon, 14 Dec 2026 01:00:00 GMT</pubDate></item></channel></rss>"
    keys = original_notice(body, NOW)
    assert keys == original_notice(body, NOW + timedelta(minutes=5))
    assert len(keys) == 1 and next(iter(keys)).startswith("provider:")


def test_original_notice_with_unexpected_response_refuses_empty_success():
    with pytest.raises(ValueError):
        original_notice(b"<html/>", NOW)
