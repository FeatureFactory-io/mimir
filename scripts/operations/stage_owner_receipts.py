"""Archive each native SES result independently of the sender and the workstation."""
from hashlib import sha256
import json
from typing import Any
from uuid import UUID

import boto3
from botocore.exceptions import ClientError

BUCKET = "mimir-heimdall-operations-411113550285-us-east-1"
TOPIC = "arn:aws:sns:us-east-1:411113550285:mimir-staging-owner-mail-results"
QUEUE = "arn:aws:sqs:us-east-1:411113550285:mimir-staging-owner-mail-results"
OWNER = "denis@nyu.edu"


def provider_receipt(payload: dict) -> dict:
    """Validate provider routing and distinguish acceptance from delivery or failure.

    :param payload: Original SES event published through the dedicated topic.
    :return: Incident, original SES message ID, owner phase and actual event type.
    :raises ValueError: For a mismatched configuration, owner or phase.
    """
    mail = payload["mail"]
    tags = mail["tags"]
    if mail["destination"] != [OWNER] or tags["ses:configuration-set"] != ["mimir-staging-owner"]:
        raise ValueError("Mail destination or configuration differs from the enrolled owner")
    incident, = tags["incident"]
    phase, = tags["phase"]
    kind = payload["eventType"]
    if (str(UUID(incident)) != incident or phase not in {"escalated","recovered"}
            or kind not in {"Send","Delivery","Reject","Bounce","Complaint","DeliveryDelay"} or not mail["messageId"]):
        raise ValueError("Unexpected mail receipt identity")
    if kind == "Delivery" and payload["delivery"]["recipients"] != [OWNER]:
        raise ValueError("Delivery omitted the designated owner")
    return dict(event=incident, phase=phase, kind=kind, message_id=mail["messageId"])


def archive(store: Any, row: dict) -> None:
    """Commit the validated native envelope before acknowledging its SQS transport.

    :param store: Versioned private evidence store.
    :param row: Original Lambda SQS row.
    :raises ValueError: If the queue or topic is outside the fixed delivery path.
    """
    envelope = json.loads(row["body"])
    if row["eventSourceARN"] != QUEUE or envelope["Type"] != "Notification" or envelope["TopicArn"] != TOPIC:
        raise ValueError("Unexpected mail receipt transport")
    result = provider_receipt(json.loads(envelope["Message"]))
    body = row["body"].encode()
    digest = sha256(body).hexdigest()
    key = f"owner/staging/{result['event']}/{result['phase']}/{result['kind']}/{digest}.json"
    try:
        store.put_object(Bucket=BUCKET,Key=key,Body=body,ContentType="application/json",IfNoneMatch="*")
    except ClientError as exc:
        if exc.response["Error"]["Code"] != "PreconditionFailed":
            raise


def handler(event: dict, context: object) -> dict:
    """Report individual delivery failures so each original stays in SQS until archived."""
    store = boto3.client("s3",region_name="us-east-1")
    failed = []
    for row in event["Records"]:
        try:
            archive(store,row)
        except (ClientError,KeyError,ValueError,TypeError) as exc:
            print("Mail receipt deferred",row["messageId"],type(exc).__name__)
            failed.append({"itemIdentifier":row["messageId"]})
    return {"batchItemFailures":failed}
