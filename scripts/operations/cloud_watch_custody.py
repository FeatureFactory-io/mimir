"""Preserve native production alarm receipts before acknowledging each queue delivery."""
from datetime import datetime
from hashlib import sha256
from typing import Any, Callable

from botocore.exceptions import ClientError
from .cloud_event_custody import checkpoint
from .production_watch import QUEUE, notice
from .staging_watch import drain_queue

BUCKET = "mimir-heimdall-operations-411113550285-us-east-1"


class ProductionReceipts:
    """Commit parsed native notifications and original incident keys."""

    def __init__(self, session: Any) -> None:
        self.s3 = session.client("s3")
        self.table = session.resource("dynamodb").Table("mimir-heimdall-event-ledger")

    def record(self, receipt: dict) -> None:
        """Persist one validated production envelope before acknowledging SQS.

        :param receipt: Parsed provider fields and original validated envelope.
        :raises ClientError: On an ambiguous archival or ledger result.
        """
        body = receipt["envelope"].encode()
        source = "intake/envelopes/" + sha256(body).hexdigest() + ".json"
        try:
            self.s3.put_object(Bucket=BUCKET, Key=source, Body=body, IfNoneMatch="*", ContentType="application/json")
        except ClientError as error:
            if error.response["Error"]["Code"] != "PreconditionFailed":
                raise
        key = receipt["key"]
        checkpoint(self.table, dict(id=key, subject=key, kind="production", attempts=0, due=0,
                                    received=datetime.fromisoformat(receipt["observed_at"]).timestamp(), source=source))


def watch(session: Any, result: dict, drain: Callable = drain_queue) -> None:
    """Publish legacy watcher signals only after the production queue and public journey are observed.

    :param session: Production observer AWS session.
    :param result: Independently observed public journey.
    :param drain: Established production queue drain with durable pre-ack receipt storage.
    :raises ClientError: On provider or transport failure.
    """
    drain(session.client("sqs"), ProductionReceipts(session), QUEUE, lambda body: {**notice(body), "envelope": body})
    if result["state"] not in {"healthy", "impaired"}:
        return
    session.client("cloudwatch").put_metric_data(Namespace="Mimir/Production", MetricData=[
        {"MetricName":"WatcherHeartbeat", "Value":1, "Unit":"Count"},
        {"MetricName":"ServiceHealthy", "Value":int(result["state"]=="healthy"), "Unit":"Count"},
    ])
