"""Correlate original incident owner delivery with independent SES transport outcomes."""
from hashlib import sha256
import json
from typing import Any

from .drill_admission import BUCKET, claim, read_record
from .stage_owner_receipts import TOPIC, provider_receipt


def certified_delivery(rows: list[dict], event: str, phase: str, message_id: str) -> bool:
    """Verify one accepted message and positive recipient-server delivery for this incident phase.

    :param rows: Parsed native SES results from the independent archive.
    :param event: Original alarm UUID.
    :param phase: Escalation or verified recovery.
    :param message_id: Provider ID from the original Standard execution.
    :return: True when both acceptance and delivery exist for the sole original message.
    :raises ValueError: For duplicate sends with different IDs, failures or crossed identities.
    """
    kinds = set()
    for row in rows:
        if (row["event"],row["phase"],row["message_id"]) != (event,phase,message_id):
            raise ValueError("Owner transport includes a different incident, phase or message")
        kinds.add(row["kind"])
    if kinds & {"Reject","Bounce","Complaint"}:
        raise ValueError("Provider reported a failed owner delivery")
    return {"Send","Delivery"} <= kinds


def archived_results(s3: Any, event: str, phase: str) -> tuple[list[dict], list[dict]]:
    """Read all original provider events and retain immutable evidence references.

    :param s3: Private provider archive.
    :param event: Original alarm UUID.
    :param phase: Expected phase.
    :return: Provider outcomes and versioned references.
    """
    rows, references = [], []
    prefix=f"owner/staging/{event}/{phase}/"
    for page in s3.get_paginator("list_objects_v2").paginate(Bucket=BUCKET,Prefix=prefix):
        for item in page.get("Contents",[]):
            obj=s3.get_object(Bucket=BUCKET,Key=item["Key"])
            body=obj["Body"].read()
            env=json.loads(body)
            row=provider_receipt(json.loads(env["Message"]))
            if (env["TopicArn"] != TOPIC or env["Type"] != "Notification" or
                    item["Key"] != prefix+row["kind"]+"/"+sha256(body).hexdigest()+".json"):
                raise ValueError("Invalid archived owner event")
            rows.append(row)
            references.append(dict(key=item["Key"],version=obj["VersionId"],sns=env["MessageId"]))
    return rows,references


def verify_after_replay(s3: Any, base: str, event: str) -> bool:
    """Join the unchanged replay and both distinct, delivered owner phases.

    :param s3: Versioned operations bucket client.
    :param base: Trial custody prefix.
    :param event: Original staging ALARM.
    :return: True when the post-replay evidence has been durably committed.
    """
    replay,_=read_record(s3,base+"replay/verified.json")
    if replay["event"] != event:
        raise ValueError("Different replay incident")
    evidence={}
    for phase in ("escalated","recovered"):
        sent,_=read_record(s3,base+"owner/"+phase+".json")
        rows,refs=archived_results(s3,event,phase)
        if sent["event"]!=event or not certified_delivery(rows,event,phase,sent["message_id"]):
            return False
        evidence[phase]={"message_id":sent["message_id"],"execution":sent["execution"],"receipts":refs}
    if evidence["escalated"]["message_id"]==evidence["recovered"]["message_id"]:
        raise ValueError("Original phases require distinct messages")
    claim(s3,base+"owner/verified.json",{"event":event,"replay":replay["message"],"deliveries":evidence})
    return True
