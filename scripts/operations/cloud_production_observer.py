"""Run the existing production journey independently of the operator workstation."""
import json
from collections.abc import Callable
from datetime import UTC, datetime
from functools import partial
from typing import Any
from uuid import UUID
from urllib.error import HTTPError, URLError

import boto3
from botocore.exceptions import BotoCoreError, ClientError

from .cloud_watch_custody import watch
from .production_watch import observe

REGION = "us-east-1"
BUCKET = "mimir-heimdall-operations-411113550285-us-east-1"
NAMESPACE = "Mimir/CloudOperations"


def check(journey: Callable[[], dict[str, Any]]) -> dict[str, Any]:
    """Observe the serving release and preserve missing provider coverage.

    :param journey: Public journey that independently resolves its serving release.
    :return: Verified journey or a bounded, nonsecret error classification.
    :raises RuntimeError: For an unexpected failure; Lambda retains the error.

    Example: check(partial(observe, session))
    """
    try:
        return {"state": "healthy", "journey": journey()}
    except ClientError as error:
        return {"state": "unknown", "error": error.response["Error"]["Code"]}
    except HTTPError as error:
        return {"state": "impaired", "error": f"HTTP {error.code}"}
    except (BotoCoreError, URLError, TimeoutError) as error:
        return {"state": "unknown", "error": type(error).__name__}
    except ValueError as error:
        return {"state": "impaired", "error": type(error).__name__}


def handler(event: dict, context: Any) -> dict[str, Any]:
    """Persist the scheduled observation and emit separate coverage and journey metrics.

    :param event: EventBridge scheduled event for the fixed production observer.
    :param context: AWS Lambda execution context.
    :return: Operational result including the AWS log correlation ID.
    :raises ValueError: If the scheduler does not match the contract.
    :raises ClientError: If evidence or metrics could not be published.

    Example: invoked by the mimir-cloud-production-observer schedule.
    """
    rule = "arn:aws:events:us-east-1:411113550285:rule/mimir-cloud-production-observer"
    if event.get("source") != "aws.events" or event.get("resources") != [rule]:
        raise ValueError("Unexpected production observer schedule")
    event_id = str(UUID(event["id"]))
    session = boto3.Session(region_name=REGION)
    result = check(partial(observe, session))
    result.update(event=event_id, request=context.aws_request_id, observed=datetime.now(UTC).isoformat())
    session.client("s3").put_object(Bucket=BUCKET, Key=f"observations/production/{event_id}.json",
                                    Body=json.dumps(result).encode(), ContentType="application/json")
    metrics = [{"MetricName": "ProductionObserverHeartbeat", "Value": 1},
               {"MetricName": "ProductionObservationAvailable", "Value": int(result["state"] != "unknown")}]
    if result["state"] != "unknown":
        metrics.append({"MetricName": "ProductionJourneyHealthy", "Value": int(result["state"] == "healthy")})
    session.client("cloudwatch").put_metric_data(Namespace=NAMESPACE, MetricData=metrics)
    print(json.dumps(result), flush=True)
    watch(session, result)
    return result
