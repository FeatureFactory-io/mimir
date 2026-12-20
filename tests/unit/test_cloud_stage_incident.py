"""Verify the physical release guard before a dispatched action."""

import copy
import unittest

from scripts.operations.cloud_stage_incident import admit_target


class TestAdmitTarget(unittest.TestCase):
    def setUp(self) -> None:
        self.stage = {"ApplicationName": "mimir-qualification", "EnvironmentName": "mimir-stage-qual",
                      "EnvironmentId": "e-nqpq6zmmpb", "CNAME": "private.example",
                      "VersionLabel": "qual-ci-200", "Status": "Ready"}
        self.origin = {"DefaultCacheBehavior": {"TargetOriginId": "serving"},
                       "Origins": {"Items": [{"Id": "serving", "DomainName": "public.example"}]}}
        self.serving = [{"ApplicationName": "mimir", "EnvironmentName": "mimir-prod", "CNAME": "public.example",
                         "Status": "Ready"}, {"ApplicationName": "mimir", "EnvironmentName": "mimir-idle",
                                               "CNAME": "idle.example", "Status": "Ready"}]
        self.instances = [{"Id": "i-06d1513b2028ffa48"}]

    def test_admit_target_with_qualified_binding_returns_serving_slot(self) -> None:
        self.assertEqual(admit_target(self.stage, self.origin, self.serving, self.instances), "mimir-prod")

    def test_admit_target_with_private_origin_refuses(self) -> None:
        self.origin["Origins"]["Items"][0]["DomainName"] = "private.example"
        with self.assertRaises(ValueError):
            admit_target(self.stage, self.origin, self.serving, self.instances)

    def test_admit_target_with_wrong_release_or_slot_refuses(self) -> None:
        for key in ("ApplicationName", "EnvironmentName", "EnvironmentId", "VersionLabel", "Status"):
            with self.subTest(key=key):
                bad = copy.deepcopy(self.stage)
                bad[key] = "other"
                with self.assertRaises(ValueError):
                    admit_target(bad, self.origin, self.serving, self.instances)

    def test_admit_target_with_replaced_instance_refuses(self) -> None:
        with self.assertRaises(ValueError):
            admit_target(self.stage, self.origin, self.serving, [{"Id": "different"}])


class TestReceiptId(unittest.TestCase):
    def test_receipt_id_with_matching_runner_output_returns_id(self) -> None:
        from scripts.operations.cloud_stage_incident import receipt_id
        command = "9a784f14-7081-4127-818b-f4cbd680d62f"
        self.assertEqual(receipt_id(f"timestamp Private stage SSM receipt {command} for i-06d1513b2028ffa48\r\n"), command)

    def test_receipt_id_with_different_target_or_duplicate_refuses(self) -> None:
        from scripts.operations.cloud_stage_incident import receipt_id
        line = "Private stage SSM receipt 9a784f14-7081-4127-818b-f4cbd680d62f for i-06d1513b2028ffa48\n"
        for log in (line.replace("i-06d1513b2028ffa48", "other"), line * 2, ""):
            with self.assertRaises(ValueError):
                receipt_id(log)


def test_job_receipt_with_colored_log_captures_only_the_private_uuid(monkeypatch, capsys):
    from scripts.operations import cloud_stage_incident as incident

    command = "9a784f14-7081-4127-818b-f4cbd680d62f"

    def fetch(argv, *, text, timeout):
        assert argv == ["gh", "api", "--allow-escape-sequences",
                        "repos/FeatureFactory-io/mimir/actions/jobs/155877419155/logs"]
        assert text and timeout > 0
        return f"\x1b[32mRunner started\x1b[0m\nPrivate stage SSM receipt {command} for {incident.INSTANCE}\n"

    monkeypatch.setattr(incident.subprocess, "check_output", fetch)
    assert incident.job_receipt(155877419155) == command
    assert capsys.readouterr().out == ""


def test_verified_briefing_with_approved_documents_binds_contents_to_receipt(tmp_path):
    from scripts.operations import cloud_stage_incident as incident

    for path in incident.BRIEFING_PATHS:
        file = tmp_path / path
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text("Approved " + path)
    context, checksum = incident.verified_briefing(tmp_path)
    assert all("Approved " + path in context for path in incident.BRIEFING_PATHS)
    assert len(checksum) == 64
    first = tmp_path / incident.BRIEFING_PATHS[0]
    first.write_text("")
    with unittest.TestCase().assertRaises(ValueError):
        incident.verified_briefing(tmp_path)


def test_read_decision_with_incomplete_or_mismatched_briefing_refuses():
    from scripts.operations import cloud_stage_incident as incident

    expected = "a" * 64
    result = {"decision": "OBSERVE", "reason": "Healthy", "context_status": "COMPLETE", "briefing_id": expected}
    assert incident.read_decision(result, expected) == "OBSERVE"
    for change in ({"context_status": "INCOMPLETE"}, {"briefing_id": "b" * 64}):
        with unittest.TestCase().assertRaises(ValueError):
            incident.read_decision(result | change, expected)


def test_authority_with_both_allowed_resources_returns_only_verified_bindings():
    from scripts.operations import cloud_stage_incident as incident

    resources = incident.RECOVERY_RESOURCES
    result = {"EvalActionName":"ssm:SendCommand","EvalDecision":"allowed","ResourceSpecificResults":[
        {"EvalResourceName":r,"EvalResourceDecision":"allowed"} for r in resources]}
    assert incident.confirm_simulation(result) == sorted(resources)
    for change in ({"EvalDecision":"implicitDeny"}, {"ResourceSpecificResults":result["ResourceSpecificResults"][:1]},
                   {"MissingContextValues":["resourceTag"]}):
        with unittest.TestCase().assertRaises(ValueError):
            incident.confirm_simulation(result | change)


def test_dispatch_with_actual_alarm_and_running_original_execution_is_admitted():
    from scripts.operations import cloud_stage_incident as incident

    event = "3b42b22f-5180-a830-a2d8-dda8fcde6fbb"
    path = f"arn:aws:states:us-east-1:411113550285:execution:MimirHeimdallStageIncident:{event}"
    result = {"name":event,"executionArn":path,"status":"RUNNING","input":'{"event":"'+event+'","state":"ALARM"}'}
    assert incident.confirm_dispatch(result, event, "ALARM") == path
    for change in ({"status":"FAILED"},{"name":"another"},{"input":"{}"}):
        with unittest.TestCase().assertRaises(ValueError):
            incident.confirm_dispatch(result | change, event, "ALARM")


def test_briefing_with_released_worker_includes_private_stage_contract():
    from pathlib import Path
    from scripts.operations import cloud_stage_incident as incident

    contract = "docs/operations/private-stage-contract.md"
    assert contract in incident.BRIEFING_PATHS
    contents = (Path(__file__).resolve().parents[2] / contract).read_text()
    for binding in (incident.ENVIRONMENT, incident.INSTANCE, incident.ALARM,
                    incident.DOCUMENT, incident.DOCUMENT_HASH):
        assert binding in contents


def test_dispatch_with_superseded_alarm_period_refuses_same_state():
    import json
    from datetime import UTC, datetime, timedelta
    import pytest
    from scripts.operations import cloud_stage_incident as incident
    event = "3b42b22f-5180-a830-a2d8-dda8fcde6fbb"
    stamp = datetime(2026, 12, 19, 18, 3, tzinfo=UTC)
    result = {"name": event, "executionArn": incident.EXECUTION_PREFIX + event, "status": "RUNNING",
              "input": json.dumps({"event": event, "state": "ALARM", "transition": stamp.isoformat()})}
    assert incident.confirm_dispatch(result, event, "ALARM", stamp) == result["executionArn"]
    with pytest.raises(ValueError):
        incident.confirm_dispatch(result, event, "ALARM", stamp + timedelta(seconds=1))
