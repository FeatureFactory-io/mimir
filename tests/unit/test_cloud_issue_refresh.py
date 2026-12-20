from datetime import UTC, datetime, timedelta

import pytest

from scripts.operations.cloud_issue_intake import provider_fields

AT = datetime(2026, 12, 20, 1, tzinfo=UTC)


def observation(offset=0, state="investigate", actions=None):
    return dict(disposition=state, provider_updated=(AT + timedelta(seconds=offset)).isoformat(),
                owner_actions=actions or {})


def test_provider_fields_with_same_second_closure_preserves_all_receipts():
    before = observation(actions={"ack": 17})
    later = observation(state="closed", actions={"verified": 42})
    assert provider_fields(before, later) == later | {"owner_actions": {"ack": 17, "verified": 42}}


def test_provider_fields_with_same_second_acknowledgement_advances_receipts():
    later = observation(actions={"ack": 17})
    assert provider_fields(observation(), later) == later


def test_provider_fields_with_old_closure_ignores_stale_wake():
    before = observation(1, actions={"ack": 17})
    assert provider_fields(before, observation(state="closed")) == before


def test_provider_fields_with_terminal_episode_keeps_verified_closure():
    before = observation(state="closed")
    assert provider_fields(before, observation(2)) == before


def test_provider_fields_with_conflicting_original_receipts_refuses():
    with pytest.raises(ValueError, match="Conflicting"):
        provider_fields(observation(actions={"ack": 1}), observation(2, actions={"ack": 2}))
