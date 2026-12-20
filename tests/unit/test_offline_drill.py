"""Require independent provider clocks, a witnessed laptop and a bounded drill window."""
from datetime import UTC, datetime, timedelta

import pytest

from scripts.operations.offline_drill import admit_offline_interval

TRIAL = "662fae63-ab0b-47ed-8f29-b5c96d98db54"
START = datetime(2026, 12, 20, 0, 15, tzinfo=UTC)


def readbacks():
    return ({"trial": TRIAL, "armed": START.isoformat(), "deadline": (START + timedelta(hours=3)).isoformat(),
             "aws_expires": (START + timedelta(minutes=15)).isoformat(),
             "github_expires": (START + timedelta(minutes=55)).isoformat()},
            {"trial": TRIAL, "sequence": 3}, START + timedelta(minutes=1), START + timedelta(hours=1))


def test_offline_interval_with_expired_workload_grants_and_stopped_pulse_admits():
    assert admit_offline_interval(*readbacks()) == TRIAL


@pytest.mark.parametrize("change", ["initial_aws_live", "initial_github_live", "pulse_recent",
                                    "pulse_before_arming", "pulse_after_grants", "wrong_trial",
                                    "first_pulse", "late", "clock_without_zone"])
def test_offline_interval_with_unproved_isolation_or_grant_refuses(change):
    arm, pulse, seen, now = readbacks()
    if change == "initial_aws_live":
        arm["aws_expires"] = (now + timedelta(minutes=1)).isoformat()
    elif change == "initial_github_live":
        arm["github_expires"] = now.isoformat()
    elif change == "pulse_recent":
        seen = now - timedelta(seconds=10)
    elif change == "pulse_before_arming":
        seen = START - timedelta(seconds=1)
    elif change == "pulse_after_grants":
        seen = START + timedelta(minutes=16)
    elif change == "wrong_trial":
        pulse["trial"] = "00000000-0000-0000-0000-000000000001"
    elif change == "first_pulse":
        pulse["sequence"] = 1
    elif change == "late":
        now = START + timedelta(hours=4)
    else:
        arm["armed"] = START.replace(tzinfo=None).isoformat()
    with pytest.raises(ValueError):
        admit_offline_interval(arm, pulse, seen, now)
