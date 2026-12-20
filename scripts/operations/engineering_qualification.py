"""Bind a historical red/green regression exercise to the original cloud investigation."""
import json
import os
from pathlib import Path
import re
import subprocess

import boto3


def task(case: dict, pull: dict, node: str) -> dict:
    """Validate work custody, repository and exact test selector before running project code.

    :param case: Strongly consistent cloud issue episode.
    :param pull: GitHub provider response for the reviewed, integrated repair.
    :param node: Full pytest node ID for the regression added by that repair.
    :return: Fixed child task with no free-form command.
    :raises ValueError: For an unbound case, unmerged fix or invalid path.
    """
    if (case.get("lane")!="engineering" or not re.fullmatch(r"issue-episode:[1-9][0-9]*:(?:opened|reopen-[0-9]+)",case["id"])
            or case["id"].split(":")[1]!=case["subject"]):
        raise ValueError("Expected a pending original investigation")
    if (pull["merged"] is not True or pull["base"]["ref"]!="main" or pull["base"]["repo"]["id"]!=1067951860
            or not re.fullmatch("[a-f0-9]{40}",pull["merge_commit_sha"])):
        raise ValueError("Expected a reviewed and merged Mimir repair")
    if not re.fullmatch(r"tests/(?:[a-zA-Z0-9_]+/)*test_[a-zA-Z0-9_]+\.py::test_[a-zA-Z0-9_]+",node):
        raise ValueError("Expected one project regression test")
    return dict(case=case["id"],issue=int(case["subject"]),pull=pull["number"],revision=pull["merge_commit_sha"],test=node)


def main() -> None:
    """Read the enrolled cloud case, GitHub issue and integrated repair into the child workspace."""
    key=os.environ["HEIMDALL_CASE"]
    pull=int(os.environ["HEIMDALL_REPAIR_PR"])
    if pull<1:
        raise ValueError("Invalid repair PR")
    aws=boto3.Session(region_name="us-east-1")
    row=aws.resource("dynamodb").Table("mimir-heimdall-event-ledger").get_item(Key={"id":key},ConsistentRead=True)["Item"]
    path="repos/FeatureFactory-io/mimir"
    def read(resource: str) -> dict:
        return json.loads(subprocess.check_output(["gh","api",path+resource]))
    issue=read("/issues/"+str(int(row["subject"])))
    if issue["node_id"]!=row["tracker_node"] or issue.get("pull_request"):
        raise ValueError("Original issue readback failed")
    value=task(row,read("/pulls/"+str(pull)),os.environ["HEIMDALL_REGRESSION"])
    Path("/tmp/engineering-task.json").write_text(json.dumps(value))
    print("Engineering case",value["case"],"repair",value["pull"],"revision",value["revision"],flush=True)


if __name__=="__main__":
    main()
