from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest

from scripts.operations.disconnect_start import after_disconnect

NOW = datetime(2026, 12, 20, tzinfo=UTC)
TRIAL = str(uuid4())


def test_after_disconnect_with_late_pulse_starts_at_silence() -> None:
    seen = NOW + timedelta(hours=4)
    enrollment = dict(trial=TRIAL, armed=NOW.isoformat(), pulse_sha256="a" * 64)
    baseline = dict(
        version="qual-ci-123",
        end=(seen + timedelta(minutes=5)).isoformat(),
        aws_expires=(seen + timedelta(minutes=17)).isoformat(),
        github_expires=(seen + timedelta(minutes=48)).isoformat(),
    )
    arm = after_disconnect(
        enrollment, baseline, seen, "original", seen + timedelta(minutes=6)
    )
    assert arm["armed"] == seen.isoformat()
    assert arm["deadline"] == (seen + timedelta(hours=3)).isoformat()
    assert arm["disconnect_pulse_version"] == "original"


def test_after_disconnect_with_pre_disconnect_baseline_rejects() -> None:
    with pytest.raises(ValueError):
        after_disconnect(
            dict(trial=TRIAL, pulse_sha256="a" * 64),
            dict(end=NOW.isoformat()),
            NOW,
            "version",
            NOW + timedelta(minutes=4),
        )


def test_advance_with_confirmed_silence_reuses_original_build_and_binds_pulse(
    monkeypatch,
) -> None:
    from unittest.mock import Mock
    import json
    from scripts.operations import disconnect_start as start

    seen = NOW + timedelta(hours=4)
    now = seen + timedelta(minutes=6)
    enrollment = dict(trial=TRIAL, armed=NOW.isoformat(), pulse_sha256="a" * 64)
    clients = {name: Mock() for name in ("s3", "codebuild")}
    aws = Mock()
    aws.client.side_effect = clients.__getitem__
    cb = clients["codebuild"]
    uid = str(uuid4())
    build = dict(id="mimir-heimdall-worker:" + uid)
    cb.start_build.return_value = {"build": build}
    monkeypatch.setattr(start, "_silent", lambda *args: ("original", seen))
    assert (
        start.advance(aws, enrollment, "first", now)["state"]
        == "collecting-disconnected-baseline"
    )
    write = clients["s3"].put_object.call_args.kwargs
    assert write["IfMatch"] == "first"
    pending = json.loads(write["Body"])
    cb.batch_get_builds.return_value = {
        "builds": [build | dict(buildStatus="IN_PROGRESS")]
    }
    assert (
        start.advance(aws, pending, "second", now)["state"]
        == "collecting-disconnected-baseline"
    )
    cb.batch_get_builds.return_value = {
        "builds": [build | dict(buildStatus="SUCCEEDED")]
    }
    baseline = dict(
        event=pending["event"],
        end=now.isoformat(),
        aws_expires=(now + timedelta(minutes=12)).isoformat(),
        github_expires=(now + timedelta(minutes=50)).isoformat(),
        version="qual-ci-123",
    )
    monkeypatch.setattr(start, "read_baseline", lambda *args: baseline)
    assert (
        start.advance(aws, pending, "second", now)["state"]
        == "waiting-for-original-grant-expiry"
    )
    cb.start_build.assert_called_once()
    assert (
        json.loads(clients["s3"].put_object.call_args.kwargs["Body"])[
            "disconnect_pulse_version"
        ]
        == "original"
    )
