"""Transfer each original GitHub wake to its canonical cloud case, preserving unfinished work."""
from datetime import UTC, datetime
import json
from typing import Any
from urllib.request import Request, build_opener

import boto3
from boto3.dynamodb.conditions import Key
from botocore.exceptions import ClientError

from .cloud_issue_catchup import observed, recover
from .cloud_issue_episode import REPO_URL, snapshot
from .github_bugs import CLOUD_ACTOR, REPO_ID
from .grant_continuity import FixedEndpoint, SECRET, renewal_state

TABLE = "mimir-heimdall-event-ledger"


class Tracker:
    """Read only the bound Mimir repository with the enrolled installation identity."""

    def __init__(self, aws: Any) -> None:
        grant=json.loads(aws.client("secretsmanager").get_secret_value(SecretId=SECRET)["SecretString"])
        if renewal_state(grant,datetime.now(UTC))=="awaiting-issuer":
            raise ValueError("Awaiting GitHub workload identity renewal")
        self._headers={"Authorization":"Bearer "+grant["token"],"Accept":"application/vnd.github+json"}
        self._http=build_opener(FixedEndpoint)
        actor=self._read("https://api.github.com/graphql",b'{"query":"{viewer{login}}"}')
        if actor["data"]["viewer"]["login"]!=CLOUD_ACTOR or self._read(REPO_URL)["node_id"]!=REPO_ID:
            raise ValueError("Incorrect cloud responder or repository")

    def _read(self,url: str,data: bytes | None=None) -> Any:
        request=Request(url,data=data,headers=self._headers)
        with self._http.open(request,timeout=12) as response:
            return json.load(response)

    def pages(self, path: str) -> list[dict]:
        """Read the complete bounded-repository collection without forwarding credentials to links."""
        rows=[]
        page=1
        while True:
            batch=self._read(f"{REPO_URL}/{path}?per_page=100&page={page}")
            rows.extend(batch)
            if len(batch)<100:
                return rows
            page+=1

    def observe(self, number: int) -> tuple[dict,list,list]:
        """Fetch the provider issue, reopen history and full original comment ledger."""
        path=f"issues/{number}"
        return self._read(REPO_URL+"/"+path),self.pages(path+"/events"),self.pages(path+"/comments")


def assign(table: Any, wake: dict, case: dict) -> None:
    """Persist the case before transferring original queue ownership, retaining work on retry.

    :param table: Cloud event ledger.
    :param wake: Strongly read original ordinary wake.
    :param case: Provider-verified canonical episode.
    :raises ClientError: When either durable write fails.
    """
    pending=case["disposition"] in {"investigate","classify"}
    row=case | {"kind":"issue-episode","first_wake":wake["id"]}
    if pending:
        row.update(lane="engineering",due=0)
    try:
        table.put_item(Item=row,ConditionExpression="attribute_not_exists(id)")
    except ClientError as error:
        if error.response["Error"]["Code"]!="ConditionalCheckFailedException":
            raise
        existing=table.get_item(Key={"id":case["id"]},ConsistentRead=True)["Item"]
        if any(existing[k]!=case[k] for k in ("subject","cycle","tracker_node")):
            raise ValueError("Existing case belongs to another issue")
    observed(table,int(case["subject"]),datetime.fromisoformat(case["provider_updated"]).timestamp())
    table.update_item(Key={"id":wake["id"]},UpdateExpression="SET episode_id=:case, tracker_observation=:obs REMOVE #lane",
                      ConditionExpression="#lane=:ordinary AND subject=:subject AND attribute_not_exists(episode_id)",
                      ExpressionAttributeNames={"#lane":"lane"},ExpressionAttributeValues={":case":case["id"],
                      ":obs":case,":ordinary":"ordinary",":subject":case["subject"]})


def handler(event: dict, context: Any) -> dict:
    """Coalesce all pending issue wakes, once per native episode across restarts.

    :param event: Scheduled AWS clock.
    :param context: Lambda invocation budget.
    :return: Count of original durable custody transfers.
    """
    aws=boto3.Session(region_name="us-east-1")
    table=aws.resource("dynamodb").Table(TABLE)
    tracker=None
    seen={}
    query=dict(IndexName="lane-due",KeyConditionExpression=Key("lane").eq("ordinary"))
    count=0
    while True:
        page=table.query(**query)
        for key in page["Items"]:
            if context.get_remaining_time_in_millis()<25000:
                return {"assigned":count,"state":"continuing"}
            if not key["id"].startswith("issue:"):
                continue
            wake=table.get_item(Key={"id":key["id"]},ConsistentRead=True).get("Item",{})
            if wake.get("lane")!="ordinary" or wake.get("kind")!="issue":
                continue
            number=int(wake["subject"])
            if number not in seen:
                tracker=tracker or Tracker(aws)
                seen[number]=tracker.observe(number)
            case=snapshot(number,*seen[number],datetime.fromtimestamp(float(wake["received"]),UTC))
            assign(table,wake,case)
            count+=1
        if "LastEvaluatedKey" not in page:
            break
        query["ExclusiveStartKey"]=page["LastEvaluatedKey"]
    tracker=tracker or Tracker(aws)
    missed=recover(table,tracker.pages("issues"),datetime.now(UTC))
    result={"assigned":count,"issues":sorted(seen),"missed_updates":missed}
    print(json.dumps(result))
    return result
