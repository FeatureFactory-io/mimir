import json

import pytest

from scripts.operations import production_watch as watch


def test_serving_binding_follows_distribution_origin_after_swap():
    distribution = {
        "Enabled": True,
        "Aliases": {"Items": [watch.HOST]},
        "DefaultCacheBehavior": {"TargetOriginId": "web"},
        "Origins": {"Items": [{"Id": "web", "DomainName": "origin.example"}]},
    }
    envs = [
        {"CNAME": "origin.example", "EnvironmentName": "mimir-idle"},
        {"CNAME": "other", "EnvironmentName": "mimir-prod"},
    ]
    assert watch.serving_slot(distribution, envs)["EnvironmentName"] == "mimir-idle"
    envs[0]["CNAME"], envs[1]["CNAME"] = "other", "origin.example"
    assert watch.serving_slot(distribution, envs)["EnvironmentName"] == "mimir-prod"
    with pytest.raises(ValueError):
        watch.serving_slot(distribution, [])


def test_production_notice_rejects_staging_and_identifies_exercise():
    message = {
        "AlarmName": "mimir-production-edge-5xx",
        "NewStateValue": "ALARM",
        "StateChangeTime": "2026-12-15T21:00:00Z",
        "NewStateReason": "Heimdall production delivery exercise",
    }
    envelope = {
        "Type": "Notification",
        "TopicArn": watch.TOPIC,
        "MessageId": "receipt",
        "Message": json.dumps(message),
    }
    assert "exercise" in watch.notice(json.dumps(envelope))["reason"]
    envelope["TopicArn"] = "staging"
    with pytest.raises(ValueError):
        watch.notice(json.dumps(envelope))
