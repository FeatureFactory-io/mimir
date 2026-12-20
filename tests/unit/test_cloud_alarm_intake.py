"""Only real alarm transitions from the agreed private AWS target can start a turn."""

import unittest

from scripts.operations.qualification_alarm import normalize

EVENT_ID = "2a180f68-ecbb-475d-91a2-9214fc9b74fc"


class TestNormalizeAlarm(unittest.TestCase):
    def setUp(self) -> None:
        self.event = {"source": "aws.cloudwatch", "detail-type": "CloudWatch Alarm State Change",
                      "region": "us-east-1", "account": "411113550285", "id": EVENT_ID,
                      "resources": ["arn:aws:cloudwatch:us-east-1:411113550285:alarm:mimir-qualification-healthy-hosts"],
                      "detail": {"alarmName": "mimir-qualification-healthy-hosts", "state": {"value": "ALARM", "timestamp": "2026-12-19T18:02:54.874Z"}}}

    def test_normalize_with_real_transition_returns_only_identifiers(self) -> None:
        self.assertEqual(normalize(self.event), {"event": EVENT_ID, "state": "ALARM", "transition": "2026-12-19T18:02:54.874000+00:00"})

    def test_normalize_with_other_source_refuses(self) -> None:
        for key in ("source", "detail-type", "region", "account", "id", "resources"):
            with self.subTest(key=key):
                with self.assertRaises(ValueError):
                    normalize({**self.event, key: "other"})

    def test_normalize_with_unknown_state_refuses(self) -> None:
        self.event["detail"]["state"]["value"] = "other"
        with self.assertRaises(ValueError):
            normalize(self.event)


def test_admit_resume_with_verified_prerequisite_matches_original_alarm_period():
    from datetime import UTC, datetime, timedelta
    from scripts.operations.qualification_resume import admit_resume

    now = datetime(2026, 12, 19, 18, 3, tzinfo=UTC)
    record = {"name": EVENT_ID, "status": "FAILED", "redriveStatus": "REDRIVABLE",
              "redriveCount": 0, "stopDate": now + timedelta(minutes=2),
              "input": '{"event":"'+EVENT_ID+'","state":"ALARM","transition":"'+now.isoformat()+'"}'}
    alarm = {"AlarmName": "mimir-qualification-healthy-hosts", "StateValue": "ALARM", "StateTransitionedTimestamp": now}
    assert admit_resume(record, alarm, now + timedelta(minutes=3)) == EVENT_ID
    for other in (alarm | {"StateValue":"OK"},alarm | {"StateTransitionedTimestamp":now+timedelta(seconds=1)}):
        with unittest.TestCase().assertRaises(ValueError):
            admit_resume(record, other, now+timedelta(minutes=3))
    for other in (record | {"status":"RUNNING"},record | {"redriveCount":1},record | {"input":"{}"}):
        with unittest.TestCase().assertRaises(ValueError):
            admit_resume(other, alarm, now+timedelta(minutes=3))
    with unittest.TestCase().assertRaises(ValueError):
        admit_resume(record, alarm, now)
