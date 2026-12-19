"""Admission checks for redeploying the isolated Mimir qualification release."""

import io
import unittest
from hashlib import sha256
from zipfile import ZipFile

from scripts.operations.qualification_release import verify_bundle


class TestReleaseBundle(unittest.TestCase):
    def setUp(self) -> None:
        self.image = "example.invalid/mimir@sha256:" + "1" * 64
        self.archive = io.BytesIO()
        with ZipFile(self.archive, "w") as archive:
            archive.writestr("docker-compose.yml", f"services:\n  web:\n    image: {self.image}\n")
        self.data = self.archive.getvalue()
        self.digest = sha256(self.data).hexdigest()

    def test_verify_bundle_with_approved_image_passes(self) -> None:
        verify_bundle(self.data, self.digest, self.image)

    def test_verify_bundle_with_changed_bytes_rejects(self) -> None:
        with self.assertRaisesRegex(ValueError, "bundle digest"):
            verify_bundle(self.data + b" ", self.digest, self.image)

    def test_verify_bundle_with_different_candidate_rejects(self) -> None:
        with self.assertRaisesRegex(ValueError, "web image"):
            verify_bundle(self.data, self.digest, self.image + "2")
