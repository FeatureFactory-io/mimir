"""Only real alarm transitions from the agreed private AWS target can start a turn."""

import unittest

from scripts.operations.qualification_alarm import normalize

EVENT_ID = "2a180f68-ecbb-475d-91a2-9214fc9b74fc"


class TestNormalizeAlarm(unittest.TestCase):
    def setUp(self) -> None:
        self.event = {"source": "aws.cloudwatch", "detail-type": "CloudWatch Alarm State Change",
                      "region": "us-east-1", "account": "411113550285", "id": EVENT_ID,
                      "resources": ["arn:aws:cloudwatch:us-east-1:411113550285:alarm:mimir-qualification-healthy-hosts"],
                      "detail": {"alarmName": "mimir-qualification-healthy-hosts", "state": {"value": "ALARM"}}}

    def test_normalize_with_real_transition_returns_only_identifiers(self) -> None:
        self.assertEqual(normalize(self.event), {"event": EVENT_ID, "state": "ALARM"})

    def test_normalize_with_other_source_refuses(self) -> None:
        for key in ("source", "detail-type", "region", "account", "id", "resources"):
            with self.subTest(key=key):
                with self.assertRaises(ValueError):
                    normalize({**self.event, key: "other"})

    def test_normalize_with_unknown_state_refuses(self) -> None:
        self.event["detail"]["state"]["value"] = "other"
        with self.assertRaises(ValueError):
            normalize(self.event)
