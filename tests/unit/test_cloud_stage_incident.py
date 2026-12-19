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
