"""Offline coverage needs a production check whose control and app evidence stay distinct."""
from unittest.mock import Mock

import pytest

from scripts.operations import cloud_production_observer as watcher


def test_check_with_healthy_sign_in_records_actual_serving_release():
    check = Mock(return_value={"slot":"mimir-prod","revision":"v0.0.88","database":"ok","login":200})
    status = watcher.check(check)
    assert status["state"] == "healthy"
    assert status["journey"]["revision"] == "v0.0.88"


def test_check_with_failed_public_journey_records_impact_without_leaking_error_text():
    check = Mock(side_effect=ValueError("private details"))
    assert watcher.check(check) == {"state":"impaired","error":"ValueError"}


def test_check_with_provider_access_failure_preserves_missing_coverage():
    from botocore.exceptions import ClientError

    failure = ClientError({"Error":{"Code":"AccessDenied","Message":"private details"}}, "GetDistribution")
    assert watcher.check(Mock(side_effect=failure)) == {"state":"unknown","error":"AccessDenied"}
