"""Check an isolated Elastic Beanstalk release bundle against its delivery receipt."""

import io
from hashlib import sha256
from zipfile import ZipFile

import yaml


def verify_bundle(data: bytes, expected_digest: str, expected_image: str) -> None:
    """Check the entire bundle before reading its container configuration.

    :param data: Bytes obtained from the approved S3 source.
    :param expected_digest: Hexadecimal SHA-256 of the reviewed release archive.
    :param expected_image: Complete ECR reference from the candidate receipt.
    :return: None on agreement.
    :raises ValueError: If the archive digest or web image differs.

    Example: verify_bundle(archive.read_bytes(), release_digest, candidate_image).
    """
    if sha256(data).hexdigest() != expected_digest:
        raise ValueError("Unapproved release bundle digest")
    with ZipFile(io.BytesIO(data)) as archive:
        compose = yaml.safe_load(archive.read("docker-compose.yml"))
    if compose["services"]["web"]["image"] != expected_image:
        raise ValueError("Release bundle web image differs from the CI candidate")
