"""Inspect Mimir's actual RDS recovery point and backup jobs for the original daily review."""
from collections import Counter
from datetime import UTC,datetime,timedelta
import json
from typing import Any

import boto3
from botocore.exceptions import ClientError

from .cloud_event_custody import checkpoint

DATABASE="huginn-db"
ARN="arn:aws:rds:us-east-1:411113550285:db:"+DATABASE
BUCKET="mimir-heimdall-operations-411113550285-us-east-1"


def summarize(db: dict, snapshots: list[dict], jobs: list[dict], now: datetime) -> dict:
    """Keep native RDS restore coverage distinct from the AWS Backup job record.

    :param db: Current enrolled RDS instance.
    :param snapshots: Enumerated automated RDS snapshots.
    :param jobs: AWS Backup jobs scoped to the same instance and daily interval.
    :param now: End of the observation window.
    :return: Measured timestamps, retention and unsuccessful work.
    :raises ValueError: If a different resource or future provider time appears.
    """
    if db["DBInstanceIdentifier"]!=DATABASE or db["DBInstanceArn"]!=ARN or any(j["ResourceArn"]!=ARN for j in jobs):
        raise ValueError("Unexpected backup source")
    if any(s["DBInstanceIdentifier"]!=DATABASE or s["SnapshotType"]!="automated" for s in snapshots):
        raise ValueError("Unexpected RDS snapshot")
    latest=max((s for s in snapshots if s["Status"]=="available"),key=lambda s:s["SnapshotCreateTime"],default=None)
    point=db.get("LatestRestorableTime")
    if (point and point>now) or (latest and latest["SnapshotCreateTime"]>now):
        raise ValueError("Unexpected future backup evidence")
    return dict(database=ARN,status=db["DBInstanceStatus"],retention_days=db["BackupRetentionPeriod"],
                observed=now.isoformat(),jobs_since=(now-timedelta(days=1)).isoformat(),
                latest_restorable=point.isoformat() if point else None,
                restorable_age_seconds=int((now-point).total_seconds()) if point else None,
                latest_automated_snapshot=latest["DBSnapshotIdentifier"] if latest else None,
                snapshot_time=latest["SnapshotCreateTime"].isoformat() if latest else None,
                aws_backup_jobs=dict(Counter(j["State"] for j in jobs)),unsuccessful_jobs=sorted(
                    j["BackupJobId"] for j in jobs if j["State"] in {"FAILED","EXPIRED","ABORTED","PARTIAL"}))


def observe(aws: Any, now: datetime) -> dict:
    """Read complete provider datasets for the enrolled database before committing custody."""
    rds=aws.client("rds")
    db,=rds.describe_db_instances(DBInstanceIdentifier=DATABASE)["DBInstances"]
    pages=rds.get_paginator("describe_db_snapshots").paginate(DBInstanceIdentifier=DATABASE,SnapshotType="automated")
    snapshots=[s for page in pages for s in page["DBSnapshots"]]
    pages=aws.client("backup").get_paginator("list_backup_jobs").paginate(ByResourceArn=ARN,
        ByCreatedAfter=now-timedelta(days=1),ByCreatedBefore=now)
    jobs=[j for page in pages for j in page["BackupJobs"]]
    return summarize(db,snapshots,jobs,now)


def handler(event: dict, context: object) -> dict:
    """Attach the first complete daily backup measurement to the original maintenance work item."""
    now=datetime.now(UTC)
    day=now.date().isoformat()
    aws=boto3.Session(region_name="us-east-1")
    store=aws.client("s3")
    table=aws.resource("dynamodb").Table("mimir-heimdall-event-ledger")
    key=f"maintenance/{day}/backup.json"
    if not any(x["Key"]==key for x in store.list_objects_v2(Bucket=BUCKET,Prefix=key,MaxKeys=1).get("Contents",[])):
        result=observe(aws,now)
        try:
            store.put_object(Bucket=BUCKET,Key=key,Body=json.dumps(result).encode(),ContentType="application/json",IfNoneMatch="*")
        except ClientError as error:
            if error.response["Error"]["Code"]!="PreconditionFailed":
                raise
    saved=store.get_object(Bucket=BUCKET,Key=key)
    evidence=json.loads(saved["Body"].read())
    if evidence["database"]!=ARN or not evidence["observed"].startswith(day):
        raise ValueError("Stored backup evidence belongs to another daily review")
    original="maintenance:"+day
    checkpoint(table,dict(id=original,subject=day,kind="maintenance",received=now.timestamp(),due=0,attempts=0))
    table.update_item(Key={"id":original},UpdateExpression="SET backup_evidence=:ref",
        ConditionExpression="subject=:day AND #kind=:maintenance",ExpressionAttributeNames={"#kind":"kind"},
        ExpressionAttributeValues={":day":day,":maintenance":"maintenance",":ref":{"key":key,"version":saved["VersionId"]}})
    return {"review":original,"key":key,"version":saved["VersionId"],"restorable":evidence["latest_restorable"],
            "unsuccessful_jobs":len(evidence["unsuccessful_jobs"])}
