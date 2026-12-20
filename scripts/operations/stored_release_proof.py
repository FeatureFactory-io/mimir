"""Resolve the exact enrolled staging command from a separately issued release certificate."""
from datetime import UTC, datetime
import json
import re
from typing import Any
from uuid import UUID

from .stage_release_certificate import BUCKET, BUILD, INSTANCE, STAGE
from .stage_web_recovery import EXPECTED_DATABASE, EXPECTED_IMAGE, EXPECTED_REVISION


def original_command(cert: dict, label: str) -> str:
    """Require the approved release, historical private journey and original worker identity.

    :param cert: Cloud archive record written by the independent certificate issuer.
    :param label: Current version from live isolated EB binding checks.
    :return: Original AWS journey command UUID.
    :raises ValueError: On any binding, provenance or chronology mismatch.
    """
    if not re.fullmatch("qual-ci-[1-9][0-9]*", label):
        raise ValueError("Expected a protected CI release")
    expected = dict(label=label,run=int(label.removeprefix("qual-ci-")),instance=INSTANCE,environment=STAGE,
                    database=EXPECTED_DATABASE,image=EXPECTED_IMAGE,source=EXPECTED_REVISION,journeys=2)
    if any(cert.get(k)!=v for k,v in expected.items()) or type(cert["job"]) is not int or cert["job"]<1:
        raise ValueError("Stored release differs from the qualified deployment")
    actor=cert["preflight"]
    if (not actor.startswith(BUILD) or str(UUID(actor[len(BUILD):]))!=actor[len(BUILD):]
            or not re.fullmatch("[0-9a-f]{40}",cert["worker_revision"])):
        raise ValueError("Invalid original worker identity")
    ended,recorded=(datetime.fromisoformat(cert[k]) for k in ("finished","recorded"))
    if any(t.tzinfo is None for t in (ended,recorded)) or not ended<=recorded<=datetime.now(UTC):
        raise ValueError("Invalid original release certificate chronology")
    return str(UUID(cert["command"]))


def archived_command(s3: Any, label: str) -> str | None:
    """Read the current exact immutable release key or signal that direct verification is needed.

    :param s3: Recovery role with read-only access to the certificate namespace.
    :param label: Live EB release.
    :return: Certified command or None if this release has no certificate yet.
    :raises ValueError: When the archive or target fails validation.
    """
    if not re.fullmatch("qual-ci-[1-9][0-9]*",label):
        raise ValueError("Unexpected private release label")
    key=f"delivery/verified/{STAGE}/{label}.json"
    listed=s3.list_objects_v2(Bucket=BUCKET,Prefix=key,MaxKeys=1)
    if not any(item["Key"]==key for item in listed.get("Contents",[])):
        return None
    resource=s3.get_object(Bucket=BUCKET,Key=key)
    if not resource.get("VersionId") or resource["VersionId"]=="null":
        raise ValueError("Expected versioned provider evidence")
    return original_command(json.loads(resource["Body"].read()),label)
