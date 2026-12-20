"""Publish reviewed fixture-maintenance patches without weakening BPE-09."""

import re
from hashlib import sha256

ALLOWED = (
    "test-data/experts/",
    "tests/e2e/test_expert_cards.py",
    "scripts/experts-staging/saga_visual_contract.py",
)


def inspect_fixture_patch(raw: bytes) -> list[str]:
    """Limit publication to reviewed ranking fixtures and their proving checks.

    :param raw: Unified diff bytes. Example: ranking fixture plus card assertions.
    :return: Changed paths. Example: ["test-data/experts/cedar-rfp-01.json"]
    :raises ValueError: Product code, unexpected paths, or an empty patch.
    """
    patch = raw.decode()
    names = re.findall(r"^diff --git a/(\S+) b/(\S+)$", patch, re.MULTILINE)
    if not names or len(names) > 10 or len(raw) > 250000:
        raise ValueError("Unsupported fixture-maintenance patch size")
    if any(
        a != b
        or not _allowed(a)
        or not re.fullmatch(r"[A-Za-z0-9_/.-]+", a)
        or any(part.startswith(".") for part in a.split("/"))
        for a, b in names
    ):
        raise ValueError("Candidate includes an unqualified fixture-maintenance target")
    if re.search(
        r"^(?:old mode |new mode |deleted file mode |rename |GIT binary patch|new file mode (?!100644))",
        patch,
        re.MULTILINE,
    ):
        raise ValueError("Unsupported candidate file mode")
    paths = [a for a, _ in names]
    if "test-data/experts/cedar-rfp-01.json" not in paths:
        raise ValueError("Fixture-maintenance publication requires the ranking fixture")
    if not any(path.startswith("tests/") for path in paths):
        raise ValueError("Fixture-maintenance publication requires proving tests")
    return paths


def reviewed_digest(raw: bytes, expected: str) -> str:
    """Bind publication to the independently reviewed patch digest.

    :param raw: Exact patch bytes.
    :param expected: SHA-256 hex digest from the review receipt.
    :return: Matching digest.
    :raises ValueError: Digest mismatch.
    """
    digest = sha256(raw).hexdigest()
    if digest != expected:
        raise ValueError("Fixture patch digest does not match the reviewed receipt")
    return digest


def _allowed(path: str) -> bool:
    return path.startswith(ALLOWED[0]) or path in ALLOWED[1:]
