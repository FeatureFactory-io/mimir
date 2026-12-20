"""Accept ordered workstation pulses using a single-trial capability and S3 server timestamps."""
from datetime import UTC,datetime
import hashlib
import hmac
import json
import re
from typing import Any,Mapping
from uuid import UUID
import boto3
from botocore.exceptions import ClientError

BUCKET="mimir-heimdall-operations-411113550285-us-east-1"


def validate_pulse(arm: Mapping[str,Any],trial: str,token: str,sequence: int,last: int,now: datetime) -> bool:
    """Bind a workstation pulse to the active trial and the previous sequence.

    :param arm: Versioned cloud authorization containing the witness digest.
    :param trial: UUID in the HTTP route.
    :param token: One-trial bearer supplied by the workstation.
    :param sequence: Submitted positive integer.
    :param last: Latest independently stored pulse sequence or zero.
    :param now: Current cloud time.
    :return: True only for the authorized successor in the bounded trial.
    """
    if arm.get("active") is not True or arm.get("mode") not in {"laptop-offline", "awaiting-disconnect"} or arm.get("trial")!=trial:
        return False
    if not isinstance(token,str) or not re.fullmatch("[0-9a-f]{64}",token):
        return False
    digest=hashlib.sha256(token.encode("ascii")).hexdigest()
    if not hmac.compare_digest(digest,arm.get("pulse_sha256","")):
        return False
    return (type(sequence) is int and sequence==last+1 and sequence>0 and
            datetime.fromisoformat(arm["armed"])<=now<=datetime.fromisoformat(arm["deadline"]))


def _pulse(store: Any,trial: str,token: str,sequence: int) -> int:
    arm=json.loads(store.get_object(Bucket=BUCKET,Key="drills/active.json")["Body"].read())
    now=datetime.now(UTC)
    if not validate_pulse(arm,trial,token,1,0,now):return 403
    key=f"drills/{trial}/laptop-pulse.json"
    seen=store.list_objects_v2(Bucket=BUCKET,Prefix=key,MaxKeys=1).get("Contents",[])
    last=0
    condition={"IfNoneMatch":"*"}
    if any(x["Key"]==key for x in seen):
        previous=store.get_object(Bucket=BUCKET,Key=key)
        last=json.loads(previous["Body"].read())["sequence"]
        condition={"IfMatch":previous["ETag"]}
    if sequence == last and last > 0:
        return 204
    if not validate_pulse(arm,trial,token,sequence,last,now):
        return 409
    try:
        store.put_object(Bucket=BUCKET,Key=key,Body=json.dumps({"trial":trial,"sequence":sequence}).encode(),
                         ContentType="application/json",**condition)
    except ClientError as exc:
        if exc.response["Error"]["Code"] in {"PreconditionFailed","ConditionalRequestConflict"}:return 409
        raise
    return 204


def receipt(store: Any, trial: str, token: str) -> dict:
    """Read one enrolled trial's machine receipts using its private invitation."""
    base = f"drills/{trial}/"
    try:
        enrollment = json.load(store.get_object(Bucket=BUCKET,Key=base+"enrollment.json")["Body"])
    except ClientError as exc:
        if exc.response["Error"]["Code"] in {"AccessDenied","NoSuchKey","404"}:
            return {"statusCode":403}
        raise
    digest = hashlib.sha256(token.encode("ascii")).hexdigest()
    if enrollment["trial"] != trial or not hmac.compare_digest(digest,enrollment["pulse_sha256"]):
        return {"statusCode":403}
    current = json.load(store.get_object(Bucket=BUCKET,Key="drills/active.json")["Body"])
    if current.get("trial") != trial:
        current = json.load(store.get_object(Bucket=BUCKET,Key=base+"outcome.json")["Body"])
    result = {k:current[k] for k in ("trial","active","armed","deadline","mode","preflight","cloud_status","checked","aws_expires","github_expires") if k in current}
    if current.get("verdict") == base+"cloud-verdict.json" and not current["active"]:
        obj = store.get_object(Bucket=BUCKET,Key=current["verdict"],VersionId=current["version"])
        proof = json.load(obj["Body"])
        if proof["trial"] != trial or proof["cloud_status"] != "verified":
            raise ValueError("Unexpected stored POS-05 verdict")
        result.update(verdict=proof,version=obj["VersionId"])
    return {"statusCode":200,"headers":{"Cache-Control":"no-store","Content-Type":"application/json"},
            "body":json.dumps(result)}


def handler(event: Mapping[str,Any], context: object) -> dict:
    """Receive a single fixed HTTPS pulse without AWS or GitHub credentials on the laptop.

    :param event: API Gateway v2 POST request.
    :param context: Lambda runtime context.
    :return: HTTP status only. The witness capability and user data are never logged.
    """
    if event.get("routeKey") not in {"GET /trials/{trial}/receipt","POST /trials/{trial}/pulse"} or event.get("isBase64Encoded"):
        return {"statusCode":404}
    try:
        trial=str(UUID(event["pathParameters"]["trial"]))
        header=event["headers"].get("authorization","")
        if not header.startswith("Bearer "):return {"statusCode":403}
        token=header.removeprefix("Bearer ")
        if not re.fullmatch("[0-9a-f]{64}",token):return {"statusCode":403}
        if event["routeKey"] == "GET /trials/{trial}/receipt":
            return receipt(boto3.client("s3",region_name="us-east-1"),trial,token)
        body=event["body"]
        if len(body)>80:return {"statusCode":400}
        sequence=json.loads(body)["sequence"]
        if type(sequence) is not int or sequence<1:return {"statusCode":400}
    except (ValueError,KeyError,TypeError):
        return {"statusCode":400}
    return {"statusCode":_pulse(boto3.client("s3",region_name="us-east-1"),trial,token,sequence)}
