from datetime import UTC, datetime, timedelta
import pytest

from scripts.operations.grant_continuity import renewal_state

NOW = datetime(2026,12,20,tzinfo=UTC)


def grant(minutes):
    return dict(installation_id="194942136",repository="FeatureFactory-io/mimir",expires_at=(NOW+timedelta(minutes=minutes)).isoformat(),token="test")


@pytest.mark.parametrize("minutes,expected",[(45,"healthy"),(30,"renew"),(12,"renew"),(0,"awaiting-issuer"),(-5,"awaiting-issuer")])
def test_renewal_state_with_remaining_grant_time_selects_route(minutes,expected):
    assert renewal_state(grant(minutes),NOW)==expected


@pytest.mark.parametrize("changes",[{"installation_id":"other"},{"repository":"other"},{"expires_at":"2026-12-20T00:00:00"},{"token":""}])
def test_renewal_state_with_wrong_identity_or_clock_refuses_dispatch(changes):
    with pytest.raises(ValueError):
        renewal_state(grant(20)|changes,NOW)
