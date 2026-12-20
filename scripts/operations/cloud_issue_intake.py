"""Transfer each original GitHub wake to its canonical cloud case, preserving unfinished work."""
from datetime import UTC, datetime
import json
from typing import Any
from urllib.request import Request, build_opener
from urllib.parse import urlencode

import boto3
from boto3.dynamodb.conditions import Key
from botocore.exceptions import ClientError

from .cloud_source_watch import recover_promotions
from .build_disposition import finish_quiet_deployments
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

    def _read(self,url: str,data: bytes | None=None,method: str | None=None) -> Any:
        headers = self._headers if data is None else {**self._headers, "Content-Type":"application/json"}
        request=Request(url,data=data,headers=headers,method=method)
        with self._http.open(request,timeout=12) as response:
            return json.load(response)

    def comment(self, number: int, body: str) -> int:
        """Publish a bound assignment and verify the identity on the returned comment."""
        if type(number) is not int or number < 1 or not body.strip():
            raise ValueError("Expected an issue number and assignment")
        result = self._read(f"{REPO_URL}/issues/{number}/comments", json.dumps({"body":body}).encode())
        if result["user"]["login"] != CLOUD_ACTOR:
            raise ValueError("Unexpected comment author")
        return int(result["id"])

    def pages(self, path: str, **filters: str) -> list[dict]:
        """Read the complete bounded-repository collection without forwarding credentials to links."""
        rows=[]
        page=1
        while True:
            query=urlencode({**filters,"per_page":100,"page":page})
            batch=self._read(f"{REPO_URL}/{path}?{query}")
            rows.extend(batch)
            if len(batch)<100:
                return rows
            page+=1

    def observe(self, number: int) -> tuple[dict,list,list]:
        """Fetch the provider issue, reopen history and full original comment ledger."""
        path=f"issues/{number}"
        return self._read(REPO_URL+"/"+path),self.pages(path+"/events"),self.pages(path+"/comments")


_PENDING_DISPOSITIONS = {"investigate", "classify"}
_CASE_IDENTITY = ("subject", "cycle", "tracker_node")


def _conditional_failure(error: ClientError) -> bool:
    return error.response["Error"]["Code"] == "ConditionalCheckFailedException"


_PROVIDER_FIELDS = ("provider_updated", "disposition", "owner_actions")
_MAX_WRITE_ATTEMPTS = 5


def provider_fields(current: dict, incoming: dict) -> dict:
    """Merge a verified provider observation with the same episode's durable receipts.

    :param current: Current canonical row.
    :param incoming: Verified GitHub snapshot of the same issue episode.
    :return: Only the three provider fields that intake owns.
    :raises ValueError: If the same owner action identifies two different comments.
    """
    previous = {key: current[key] for key in _PROVIDER_FIELDS}
    old = datetime.fromisoformat(previous["provider_updated"])
    new = datetime.fromisoformat(incoming["provider_updated"])
    terminal = previous["disposition"] not in _PENDING_DISPOSITIONS
    pending = incoming["disposition"] in _PENDING_DISPOSITIONS
    if new < old or (terminal and pending):
        return previous
    receipts = previous["owner_actions"] | incoming["owner_actions"]
    if any(receipts[key] != value for key, value in previous["owner_actions"].items()):
        raise ValueError("Conflicting original GitHub owner action receipts")
    disposition = incoming["disposition"]
    if new == old and (terminal or pending):
        disposition = previous["disposition"]
    return dict(provider_updated=incoming["provider_updated"], disposition=disposition, owner_actions=receipts)


def _replace_snapshot(table: Any, existing: dict, fields: dict) -> dict:
    """Compare the original identity, provider fields and work ownership before writing."""
    checked = (*_CASE_IDENTITY, "kind", *_PROVIDER_FIELDS)
    conditions = [f"#{key}=:old_{key}" for key in checked]
    names = {f"#{key}": key for key in checked}
    values = {f":old_{key}": existing[key] for key in checked}
    values.update({f":new_{key}": value for key, value in fields.items()})
    expression = "SET " + ", ".join(f"#{key}=:new_{key}" for key in fields)
    if fields["disposition"] not in _PENDING_DISPOSITIONS and existing.get("lane") == "engineering":
        conditions.append("#lane=:engineering")
        names.update({"#lane": "lane", "#due": "due"})
        values[":engineering"] = "engineering"
        expression += " REMOVE #lane, #due"
    return table.update_item(Key={"id": existing["id"]}, UpdateExpression=expression,
                             ConditionExpression=" AND ".join(conditions),ExpressionAttributeNames=names,
                             ExpressionAttributeValues=values,ReturnValues="ALL_NEW")["Attributes"]


def _refresh_case(table: Any, wake: dict, case: dict) -> dict:
    """Create the issue episode or advance it without overwriting concurrent progress."""
    row = case | {"kind": "issue-episode", "first_wake": wake["id"]}
    if case["disposition"] in _PENDING_DISPOSITIONS:
        row.update(lane="engineering", due=0)
    try:
        table.put_item(Item=row, ConditionExpression="attribute_not_exists(id)")
        return row
    except ClientError as error:
        if not _conditional_failure(error):
            raise
    for _ in range(_MAX_WRITE_ATTEMPTS):
        existing = table.get_item(Key={"id": case["id"]}, ConsistentRead=True)["Item"]
        if existing.get("kind") != "issue-episode" or any(existing.get(k) != case[k] for k in _CASE_IDENTITY):
            raise ValueError("Existing case belongs to another issue")
        fields = provider_fields(existing, case)
        if all(existing[k] == value for k, value in fields.items()):
            return existing
        try:
            return _replace_snapshot(table, existing, fields)
        except ClientError as error:
            if not _conditional_failure(error):
                raise
    raise RuntimeError("Concurrent case updates prevented custody transfer; retain original wake")


def assign(table: Any, wake: dict, case: dict) -> None:
    """Persist the verified case before transferring original queue ownership."""
    if wake.get("kind") != "issue" or wake.get("subject") != case["subject"]:
        raise ValueError("Wake belongs to another issue")
    canonical = _refresh_case(table, wake, case)
    observed(table, int(case["subject"]), datetime.fromisoformat(canonical["provider_updated"]).timestamp())
    try:
        table.update_item(
            Key={"id": wake["id"]},
            UpdateExpression="SET episode_id=:case, tracker_observation=:obs REMOVE #lane",
            ConditionExpression="#kind=:issue AND #lane=:ordinary AND subject=:subject AND attribute_not_exists(episode_id)",
            ExpressionAttributeNames={"#kind": "kind", "#lane": "lane"},
            ExpressionAttributeValues={":case": case["id"], ":obs": case, ":issue": "issue",
                                       ":ordinary": "ordinary", ":subject": case["subject"]},
        )
    except ClientError as error:
        if not _conditional_failure(error):
            raise
        current = table.get_item(Key={"id": wake["id"]}, ConsistentRead=True).get("Item", {})
        if (current.get("kind") != "issue" or current.get("subject") != case["subject"]
                or current.get("episode_id") != case["id"] or "lane" in current):
            raise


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
    from .bpe09_handoff import route_pending
    dispatched=route_pending(table,tracker,aws)
    missed=recover(table,tracker.pages("issues", state="all"),datetime.now(UTC))
    promotions=recover_promotions(tracker,table,datetime.now(UTC))
    builds=finish_quiet_deployments(table,tracker,datetime.now(UTC))
    result={"bpe09_requests":dispatched,"assigned":count,"issues":sorted(seen),"missed_updates":missed,"quiet_deployment_dispositions":builds,"production_promotions":promotions}
    from .offline_bug import check_trial
    result["offline_bug"]=check_trial(aws,tracker,table,datetime.now(UTC))
    print(json.dumps(result))
    return result
