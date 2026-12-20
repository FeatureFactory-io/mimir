"""Render the Mimir watcher workload role, certificate trust and fixed host sampling command."""

import base64
import gzip
import json
import sys
from datetime import UTC, datetime
from pathlib import Path

from cryptography import x509

from . import production_watch as prod
from .pos.catalog import SAMPLER_DOCUMENT as DOCUMENT
from .staging_watch import ACCOUNT, REGION

ROLE = "MimirHeimdallWatcher"

CLIENT = "mimir-heimdall-watcher"
REGIONAL = f"{REGION}:{ACCOUNT}"


def sampler() -> dict:
    """Embed reviewed source in the SSM document. Role callers supply only window and scope."""
    source = Path(__file__).with_name("pos").joinpath("host.py").read_bytes()
    payload = base64.b64encode(gzip.compress(source, mtime=0)).decode()
    return {
        "schemaVersion": "2.2",
        "description": "Read bounded POS metrics from a Mimir host",
        "parameters": {
            "WindowEnd": {"type": "String", "allowedPattern": "^[0-9]{10}$"},
            "IncludeDatabase": {"type": "String", "allowedValues": ["yes", "no"]},
        },
        "mainSteps": [
            {
                "action": "aws:runShellScript",
                "name": "readMetrics",
                "inputs": {
                    "timeoutSeconds": "90",
                    "runCommand": [
                        "set -eu",
                        "set -- --end '{{ WindowEnd }}' --compressed",
                        """if [ '{{ IncludeDatabase }}' = yes ]; then set -- "$@" --shared; fi""",
                        f"""printf %s '{payload}' | base64 -d | gzip -dc | python3 - "$@" """.strip(),
                    ],
                },
            }
        ],
    }


def allow(actions: list[str], resource, **condition) -> dict:
    statement = {"Effect": "Allow", "Action": actions, "Resource": resource}
    if condition:
        statement["Condition"] = condition
    return statement


def policy() -> dict:
    """Scope runtime permissions to operational reads, namespaced writes and the fixed sampler."""
    queues = [
        "mimir-production-operations",
        "mimir-staging-operations",
        "mimir-heimdall-events",
    ]
    return {
        "Version": "2012-10-17",
        "Statement": [
            allow(
                [
                    "elasticbeanstalk:DescribeEnvironments",
                    "elasticbeanstalk:DescribeEnvironmentResources",
                    "elasticbeanstalk:DescribeEnvironmentHealth",
                    "ec2:DescribeInstances",
                    "autoscaling:DescribeAutoScalingGroups",
                    "cloudwatch:GetMetricData",
                    "cloudwatch:GetMetricStatistics",
                    "cloudwatch:DescribeAlarms",
                    "cloudwatch:DescribeAlarmHistory",
                    "ssm:GetCommandInvocation",
                ],
                "*",
                StringEquals={"aws:RequestedRegion": REGION},
            ),
            allow(
                ["cloudfront:GetDistribution", "cloudfront:GetDistributionConfig"],
                f"arn:aws:cloudfront::{ACCOUNT}:distribution/{prod.DISTRIBUTION}",
            ),
            allow(
                ["sqs:GetQueueUrl", "sqs:ReceiveMessage", "sqs:DeleteMessage"],
                [f"arn:aws:sqs:{REGIONAL}:{q}" for q in queues],
            ),
            allow(
                ["cloudwatch:PutMetricData"],
                "*",
                StringEquals={
                    "aws:RequestedRegion": REGION,
                    "cloudwatch:namespace": [
                        "Mimir/Production",
                        "Mimir/Staging",
                        "Mimir/POS",
                    ],
                },
            ),
            allow(["ssm:SendCommand"], f"arn:aws:ssm:{REGIONAL}:document/{DOCUMENT}"),
            allow(
                ["ssm:SendCommand"],
                f"arn:aws:ec2:{REGIONAL}:instance/*",
                StringEquals={
                    "ssm:resourceTag/elasticbeanstalk:environment-name": [
                        "mimir-idle",
                        "mimir-prod",
                    ]
                },
            ),
        ],
    }


def days_remaining(cert: x509.Certificate, now: datetime) -> int:
    """Return whole days to certificate expiry, including negative values after expiry."""
    return (cert.not_valid_after_utc - now).days


def publish_expiry(session, arn: str) -> None:
    """Measure the certificate used by the scheduled collector after authenticating it."""
    if session.profile_name != "heimdall":
        return
    if not arn.startswith(f"arn:aws:sts::{ACCOUNT}:assumed-role/{ROLE}/"):
        raise ValueError("Watcher profile resolved to an unexpected principal")
    cert = x509.load_pem_x509_certificate(
        (Path.home() / ".local/share/mimir-heimdall-identity/watcher.pem").read_bytes()
    )
    session.client("cloudwatch").put_metric_data(
        Namespace="Mimir/Production",
        MetricData=[
            {
                "MetricName": "WorkloadCertificateDaysRemaining",
                "Value": days_remaining(cert, datetime.now(UTC)),
                "Unit": "None",
            }
        ],
    )


def template(ca: str) -> dict:
    anchor = {"Fn::GetAtt": ["Anchor", "TrustAnchorArn"]}
    role = {"Fn::GetAtt": ["Watcher", "Arn"]}
    trust = {
        "Effect": "Allow",
        "Principal": {"Service": "rolesanywhere.amazonaws.com"},
        "Action": ["sts:AssumeRole", "sts:TagSession", "sts:SetSourceIdentity"],
        "Condition": {
            "ArnEquals": {"aws:SourceArn": anchor},
            "StringEquals": {
                "aws:SourceAccount": ACCOUNT,
                "aws:PrincipalTag/x509Subject/CN": CLIENT,
            },
        },
    }
    return {
        "AWSTemplateFormatVersion": "2010-09-09",
        "Resources": {
            "Expiry": {
                "Type": "AWS::CloudWatch::Alarm",
                "Properties": {
                    "AlarmName": "mimir-production-identity-expiry",
                    "AlarmDescription": "Rotate Heimdall Keychain identity before expiry. See docs/operations/workload-identity.md.",
                    "Namespace": "Mimir/Production",
                    "MetricName": "WorkloadCertificateDaysRemaining",
                    "Period": 300,
                    "Statistic": "Minimum",
                    "Threshold": 30,
                    "ComparisonOperator": "LessThanThreshold",
                    "EvaluationPeriods": 1,
                    "TreatMissingData": "notBreaching",
                    "AlarmActions": [prod.TOPIC],
                    "OKActions": [prod.TOPIC],
                },
            },
            "Anchor": {
                "Type": "AWS::RolesAnywhere::TrustAnchor",
                "Properties": {
                    "Name": ROLE,
                    "Enabled": False,
                    "Source": {
                        "SourceType": "CERTIFICATE_BUNDLE",
                        "SourceData": {"X509CertificateData": ca},
                    },
                },
            },
            "Watcher": {
                "Type": "AWS::IAM::Role",
                "Properties": {
                    "RoleName": ROLE,
                    "MaxSessionDuration": 3600,
                    "AssumeRolePolicyDocument": {
                        "Version": "2012-10-17",
                        "Statement": [trust],
                    },
                    "Policies": [
                        {"PolicyName": "WatchMimir", "PolicyDocument": policy()}
                    ],
                },
            },
            "SessionProfile": {
                "Type": "AWS::RolesAnywhere::Profile",
                "Properties": {
                    "Name": ROLE,
                    "Enabled": False,
                    "RoleArns": [role],
                    "DurationSeconds": 3600,
                },
            },
            "Sampler": {
                "Type": "AWS::SSM::Document",
                "Properties": {
                    "Name": DOCUMENT,
                    "DocumentType": "Command",
                    "UpdateMethod": "NewVersion",
                    "Content": sampler(),
                },
            },
        },
        "Outputs": {
            "AnchorArn": {"Value": anchor},
            "RoleArn": {"Value": role},
            "ProfileArn": {"Value": {"Fn::GetAtt": ["SessionProfile", "ProfileArn"]}},
        },
    }


if __name__ == "__main__":
    print(json.dumps(template(Path(sys.argv[1]).read_text())))
