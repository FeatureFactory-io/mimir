"""Contract tests for the private-host recovery document's target selection."""

import unittest

from scripts.operations.stage_web_recovery import recovery_decision


class TestRecoveryDecision(unittest.TestCase):
    def setUp(self) -> None:
        self.image = "stage@sha256:" + "1" * 64
        self.revision = "a" * 40
        self.database = "mimir_stage_" + "b" * 20
        self.env = {
            "MIMIR_RELEASE_MODE": "staging", "MIMIR_DEPLOYMENT_ENV": "mimir-stage-qual",
            "MIMIR_EXPECT_ROLE": "mimir_stage", "MIMIR_EXPECT_DB": self.database,
            "MIMIR_GIT_REVISION": self.revision,
            "DATABASE_URL": f"postgresql://mimir_stage@huginn-db.cmd1ovmhpsfb.us-east-1.rds.amazonaws.com:5432/{self.database}?sslmode=verify-full&sslrootcert=/etc/pki/mimir-rds/ca.pem",
        }

    def decide(self, state: str = "exited", image: str | None = None) -> str:
        return recovery_decision(self.env, state, image or self.image, self.image, self.revision, self.database)

    def test_recovery_decision_with_stopped_qualified_stage_starts_web(self) -> None:
        self.assertEqual(self.decide(), "start")

    def test_recovery_decision_with_running_qualified_stage_keeps_web(self) -> None:
        self.assertEqual(self.decide("running"), "verify")

    def test_recovery_decision_with_unexpected_state_refuses(self) -> None:
        with self.assertRaises(ValueError):
            self.decide("dead")

    def test_recovery_decision_with_wrong_image_refuses(self) -> None:
        with self.assertRaises(ValueError):
            self.decide(image="wrong")

    def test_recovery_decision_with_wrong_binding_refuses(self) -> None:
        for key in self.env:
            with self.subTest(key=key):
                saved = self.env[key]
                self.env[key] = "different"
                with self.assertRaises(ValueError):
                    self.decide()
                self.env[key] = saved
