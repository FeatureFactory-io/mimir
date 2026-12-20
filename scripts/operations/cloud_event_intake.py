"""Receive original service and delivery events into the durable OAN cloud ledger."""
from decimal import Decimal
import hashlib
import logging
from typing import Any, Mapping

import boto3
from botocore.exceptions import ClientError

from . import events
from .cloud_event_custody import checkpoint
from .monitoring_group import raw_receipt

QUEUE = "arn:aws:sqs:us-east-1:411113550285:mimir-heimdall-events"
BUCKET = "mimir-heimdall-operations-411113550285-us-east-1"
LOG = logging.getLogger(__name__)


def receive(record: Mapping[str, Any], store: Any, ledger: Any) -> None:
    """Validate and durably archive one envelope before returning SQS custody.

    :param record: AWS native queue record.
    :param store: Versioned operations bucket client.
    :param ledger: Event table retaining work and notification progress.
    :raises ValueError: If the queue source or provider scope differs.
    :raises ClientError: If durable custody cannot be verified.
    """
    if record.get("eventSourceARN") != QUEUE:
        raise ValueError("Unexpected queue")
    body = record["body"]
    raw = raw_receipt(body)
    decoded = None if raw else events.decode(body)
    data = body.encode()
    key = "intake/envelopes/" + hashlib.sha256(data).hexdigest() + ".json"
    try:
        store.put_object(Bucket=BUCKET,Key=key,Body=data,IfNoneMatch="*",ContentType="application/json")
    except ClientError as exc:
        if exc.response["Error"]["Code"] != "PreconditionFailed":
            raise
    if decoded:
        identifier, kind, subject = decoded
        received = Decimal(record["attributes"]["SentTimestamp"]) / 1000
        checkpoint(ledger, dict(id=identifier,kind=kind,subject=str(subject),received=received,
                                attempts=0,due=0,source=key))
    LOG.info("Cloud event intake committed", extra={"sqs_id": record["messageId"], "source": key})


def handler(event: Mapping[str, Any], context: object) -> dict:
    """Return per-message failures so SQS retains each incomplete transfer.

    :param event: Native Lambda queue batch.
    :param context: Lambda invocation context.
    :return: Message IDs to retry.
    """
    session = boto3.Session(region_name="us-east-1")
    ledger = session.resource("dynamodb").Table("mimir-heimdall-event-ledger")
    store = session.client("s3")
    failures = []
    for record in event["Records"]:
        try:
            receive(record,store,ledger)
        except Exception as exc:
            LOG.error("Intake failed id=%s error=%s",record["messageId"],type(exc).__name__)
            failures.append({"itemIdentifier":record["messageId"]})
    return {"batchItemFailures":failures}
