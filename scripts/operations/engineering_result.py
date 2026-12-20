"""Persist the qualified cloud child's original red/green outcome."""
from datetime import UTC, datetime
import json
import os
from pathlib import Path
import subprocess
import sys
from xml.etree import ElementTree

import boto3

BUCKET="mimir-heimdall-operations-411113550285-us-east-1"


def main() -> None:
    """Verify the intended test passed, ask the child for disposition and record cloud evidence."""
    task=json.loads(Path("/tmp/engineering-task.json").read_text())
    case,=ElementTree.parse("/tmp/after.xml").findall(".//testcase")
    if list(case) or case.attrib["name"]!=task["test"].split("::")[-1]:
        raise ValueError("Unexpected final regression result")
    actor=os.environ["HEIMDALL_CLOUD_ACTOR"]
    if actor!="featurefactory-mimir-heimdall[bot]":
        raise ValueError("Unverified child actor")
    prompt=(f"You are the Heimdall engineering child for {task['case']}. Regression {task['test']} failed "
            f"on the original parent with the expected error and passed on reviewed merge {task['revision']}. "
            "Summarize the engineering result and the remaining production verification in two sentences. "
            "Do not use tools or claim a production deployment.")
    output="/tmp/engineering-disposition.txt"
    subprocess.run(["codex","exec","--skip-git-repo-check","--ephemeral","--sandbox","read-only",
        "-c",'model_provider="amazon-bedrock-runtime"',"-m","us.openai.gpt-6.2-sol","-o",output,prompt],check=True)
    session=boto3.Session(region_name="us-east-1")
    build=os.environ["CODEBUILD_BUILD_ID"]
    evidence=dict(task=task,build=build,actor=actor,aws=session.client("sts").get_caller_identity()["Arn"],
                  timestamp=datetime.now(UTC).isoformat(),python=sys.version.split()[0],test=case.attrib["name"],
                  original="expected-failure",merged="passed",browser="chromium-started",model=Path(output).read_text().strip())
    key=f"engineering/qualification/{task['case']}/{build.split(':')[-1]}.json"
    result=session.client("s3").put_object(Bucket=BUCKET,Key=key,Body=json.dumps(evidence).encode(),IfNoneMatch="*")
    session.resource("dynamodb").Table("mimir-heimdall-event-ledger").update_item(Key={"id":task["case"]},
        ConditionExpression="#l=:lane AND subject=:subject",UpdateExpression="SET engineering_qualification=:ref",
        ExpressionAttributeNames={"#l":"lane"},ExpressionAttributeValues={":lane":"engineering",":subject":str(task["issue"]),
        ":ref":{"s3":key,"version":result["VersionId"],"build":build}})
    print("Recorded engineering qualification",task["case"],key,result["VersionId"],flush=True)


if __name__=="__main__":
    main()
