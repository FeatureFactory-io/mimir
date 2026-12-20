"""Admit an offline exercise only against cloud timestamps and witnessed workload grants."""
from datetime import datetime, timedelta
from typing import Any
from uuid import UUID

QUIET_PERIOD = timedelta(minutes=3)
MAX_TRIAL = timedelta(hours=3)
MIN_PULSES = 2
Record = dict[str, Any]


def admit_offline_interval(arm: Record, pulse: Record, last_seen: datetime, now: datetime) -> str:
    """Check both grant expirations inside the verified laptop silence interval.

    :param arm: Cloud-owned record of the trial, deadline and original provider expirations.
    :param pulse: Latest laptop pulse body for the same trial.
    :param last_seen: S3's LastModified timestamp for the pulse.
    :param now: Cloud admission time.
    :return: Bounded drill UUID after all checks pass.
    :raises ValueError: When a clock, trial, pulse, expiration or deadline is invalid.

    Example: call with the AWS readbacks immediately before granting the fault action.
    """
    trial = str(UUID(arm["trial"]))
    if pulse.get("trial") != trial or type(pulse.get("sequence")) is not int or pulse["sequence"] < MIN_PULSES:
        raise ValueError("The laptop has not established this drill's heartbeat")
    armed, deadline, aws_expiry, github_expiry = (
        datetime.fromisoformat(arm[field]) for field in ("armed", "deadline", "aws_expires", "github_expires"))
    if any(stamp.tzinfo is None for stamp in (armed, deadline, aws_expiry, github_expiry, last_seen, now)):
        raise ValueError("A drill evidence clock has no timezone")
    if not armed <= last_seen < min(aws_expiry, github_expiry):
        raise ValueError("The laptop pulse does not precede both original grant expirations")
    if not max(aws_expiry, github_expiry) < now <= deadline <= armed + MAX_TRIAL:
        raise ValueError("Original credentials are live or the trial window has expired")
    if now - last_seen < QUIET_PERIOD:
        raise ValueError("The laptop heartbeat is still recent")
    return trial
