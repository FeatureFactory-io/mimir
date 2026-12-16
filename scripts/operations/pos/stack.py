"""Render the Mimir POS dashboard and reproducible CloudFormation alarm definitions."""

import json

from ..staging_watch import ACCOUNT, REGION
from ..monitoring_group import RAW_TOPIC
from .catalog import APPLICATION, DATABASE, name
from .collect import NAMESPACE

NATIVE_DB = {"FreeStorageSpace", "WriteLatency", "ReadLatency"}
PANELS = {
    "Public health and independent sign-in": [
        "ProbeReachable",
        "ProbeExpectedStatus",
        "DatabaseReady",
        "ReleaseMatches",
        "EnvironmentMatches",
        "ReadinessHealthy",
        "JourneyHealthy",
    ],
    "External latency (ms)": ["ProbeLatencyMs", "JourneyLatencyMs"],
    "Django completions per five minutes": [
        "UserRequests",
        "User5xx",
        "UnpairedCompletions",
    ],
    "Django errors (%)": ["UserErrorRate", "ImpactingErrorRate"],
    "Django latency (ms)": ["UserP95Ms"],
    "Role minimum headroom (%)": [
        "HostHeadroomPct",
        "ContainerHeadroomPct",
        "FilesystemFreePct",
        "FilesystemInodesFreePct",
    ],
    "Gunicorn staffing and failures": [
        "WorkerAvailabilityPct",
        "GunicornTimeouts",
        "GunicornUnexpectedExits",
    ],
    "Telemetry coverage": ["ExpectedActive", "ObservedHosts", "TelemetryHealthy"],
    "Container failures this window": ["OOMDelta", "RestartDelta"],
}
DETAILS = {
    "Django latency by route family (ms)": ("RouteFamily", "RouteP95Ms"),
    "Traffic by route and status": ("RouteFamily,StatusClass", "RouteRequests"),
    "EC2 CPU by current role (%)": ("InstanceId", "CPUUtilization"),
    "Container working set (bytes)": (
        "Container,InstanceId",
        "ContainerWorkingSetBytes",
    ),
    "Writable filesystem free (bytes)": ("InstanceId,Mount", "FilesystemFreeBytes"),
    "Filesystem hours to exhaustion when declining": (
        "InstanceId,Mount",
        "FilesystemHoursLeft",
    ),
    "Writable filesystem free inodes": ("InstanceId,Mount", "FilesystemFreeInodes"),
    "EBS queue length": ("VolumeId", "VolumeQueueLength"),
    "EBS read latency (ms)": ("VolumeId", "VolumeReadLatencyMs"),
    "EBS write latency (ms)": ("VolumeId", "VolumeWriteLatencyMs"),
    "EBS stalled IO check": ("VolumeId", "VolumeStalledIOCheck"),
    "Log growth (bytes/sec)": ("InstanceId", "LogGrowthBytesPerSecond"),
}


def dashboard() -> str:
    widgets = []

    def panel(title, rows):
        i = len(widgets)
        widgets.append(
            {
                "type": "metric",
                "x": (i % 2) * 12,
                "y": (i // 2) * 6,
                "width": 12,
                "height": 6,
                "properties": {
                    "view": "timeSeries",
                    "region": REGION,
                    "title": title,
                    "period": 300,
                    "stat": "Average",
                    "metrics": rows,
                },
            }
        )

    for title, metrics in PANELS.items():
        panel(
            title,
            [
                [NAMESPACE, m, "Environment", role]
                for role in ("Production", "Staging")
                for m in metrics
            ],
        )
    for title, (dims, metric) in DETAILS.items():
        expression = f"""SEARCH('{{{NAMESPACE},Environment,{dims}}} MetricName="{metric}"', 'Average', 300)"""
        panel(title, [[{"expression": expression, "id": "q1"}]])
    for title, metrics in {
        "Galdr queue": ["GaldrPending", "GaldrProcessing"],
        "Galdr age (seconds)": [
            "GaldrOldestPendingSeconds",
            "GaldrLastReviewAgeSeconds",
        ],
        "PostgreSQL connections": ["DBUsableConnections", "DBUsedConnections"],
    }.items():
        panel(title, [[NAMESPACE, m, "Environment", "SharedDatabase"] for m in metrics])
    panel(
        "Galdr threads observed on each role",
        [
            [NAMESPACE, "GaldrLiveThreads", "Environment", r]
            for r in ("Production", "Staging")
        ],
    )
    for title, metrics in {
        "RDS free storage and memory (bytes)": ["FreeStorageSpace", "FreeableMemory"],
        "RDS IO latency (seconds)": ["ReadLatency", "WriteLatency"],
        "RDS CPU (%)": ["CPUUtilization"],
    }.items():
        panel(
            title,
            [["AWS/RDS", m, "DBInstanceIdentifier", "huginn-db"] for m in metrics],
        )
    panel(
        "Public CloudFront 4xx and 5xx (%)",
        [
            [
                "AWS/CloudFront",
                m,
                "DistributionId",
                "E327XORZJUU2N2",
                "Region",
                "Global",
            ]
            for m in ("4xxErrorRate", "5xxErrorRate")
        ],
    )
    return json.dumps({"widgets": widgets}, separators=(",", ":"))


def template() -> dict:
    resources = {
        "Dashboard": {
            "Type": "AWS::CloudWatch::Dashboard",
            "Properties": {"DashboardName": "Mimir-POS", "DashboardBody": dashboard()},
        }
    }
    for role in ("Production", "Staging"):
        for r in APPLICATION + (DATABASE if role == "Production" else ()):
            native = r.metric in NATIVE_DB
            environment = "SharedDatabase" if r in DATABASE else role
            topic = f"arn:aws:sns:{REGION}:{ACCOUNT}:mimir-{role.lower()}-operations"
            props = {
                "AlarmName": name(role, r),
                "Namespace": "AWS/RDS" if native else NAMESPACE,
                "MetricName": r.metric,
                "Dimensions": [
                    {
                        "Name": "DBInstanceIdentifier" if native else "Environment",
                        "Value": "huginn-db" if native else environment,
                    }
                ],
                "Period": 300,
                "Statistic": "Maximum" if r.high else "Minimum",
                "Threshold": r.limit,
                "ComparisonOperator": (
                    "GreaterThanThreshold" if r.high else "LessThanThreshold"
                ),
                "TreatMissingData": r.missing,
                "EvaluationPeriods": r.periods,
                "AlarmDescription": f"Heimdall • {environment} • {'page' if r.page else 'warning / maintenance'} • docs/operations/pos-baseline.md",
            }
            props["ActionsEnabled"] = {"Fn::If": ["Notify", True, False]}
            if r.suffix == "telemetry":
                topic = RAW_TOPIC
            if r.page:
                props.update(AlarmActions=[topic], OKActions=[topic])
            resources[role + r.suffix.replace("-", "").title()] = {
                "Type": "AWS::CloudWatch::Alarm",
                "Properties": props,
            }
    return {
        "AWSTemplateFormatVersion": "2010-09-09",
        "Parameters": {
            "Notify": {
                "Type": "String",
                "Default": "false",
                "AllowedValues": ["true", "false"],
            }
        },
        "Conditions": {"Notify": {"Fn::Equals": [{"Ref": "Notify"}, "true"]}},
        "Resources": resources,
    }


if __name__ == "__main__":
    print(json.dumps(template()))
