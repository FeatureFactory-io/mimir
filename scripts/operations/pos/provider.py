"""Collect provider-side observations against the current instance and attached EBS volumes."""

from datetime import UTC, datetime

EC2 = {
    "CPUUtilization": "Average",
    "CPUCreditBalance": "Minimum",
    "StatusCheckFailed": "Maximum",
}
EBS = {
    "VolumeQueueLength": "Average",
    "VolumeTotalReadTime": "Sum",
    "VolumeTotalWriteTime": "Sum",
    "VolumeReadOps": "Sum",
    "VolumeWriteOps": "Sum",
    "VolumeStalledIOCheck": "Maximum",
    "VolumeIOPSExceededCheck": "Maximum",
    "VolumeThroughputExceededCheck": "Maximum",
}


def verified_instance(ec2, instance: str, target: dict) -> dict:
    """Require EC2's EB tags to agree with the resolved deployment before sampling."""
    host = ec2.describe_instances(InstanceIds=[instance])["Reservations"][0][
        "Instances"
    ][0]
    tags = {tag["Key"]: tag["Value"] for tag in host.get("Tags", [])}
    if (
        host["InstanceId"] != instance
        or tags.get("elasticbeanstalk:environment-id") != target["EnvironmentId"]
        or tags.get("elasticbeanstalk:environment-name") != target["EnvironmentName"]
    ):
        raise ValueError("EC2 instance does not match resolved EB environment")
    return host


def native(window, host: dict, cw, instance: str) -> None:
    """Read the latest published period in a bounded window; preserve source timestamp."""
    sources = [("AWS/EC2", "InstanceId", instance, EC2)]
    sources.extend(
        ("AWS/EBS", "VolumeId", m["Ebs"]["VolumeId"], EBS)
        for m in host["BlockDeviceMappings"]
        if "Ebs" in m
    )
    for namespace, dim, resource, metrics in sources:
        queries = [
            {
                "Id": "m" + str(i),
                "MetricStat": {
                    "Metric": {
                        "Namespace": namespace,
                        "MetricName": key,
                        "Dimensions": [{"Name": dim, "Value": resource}],
                    },
                    "Period": 300,
                    "Stat": stat,
                },
            }
            for i, (key, stat) in enumerate(metrics.items())
        ]
        data = cw.get_metric_data(
            StartTime=datetime.fromtimestamp(window.end - 900, UTC),
            EndTime=datetime.fromtimestamp(window.end + 1, UTC),
            MetricDataQueries=queries,
        )
        points = {}
        for row in data["MetricDataResults"]:
            if not row["Values"]:
                continue
            key = list(metrics)[int(row["Id"][1:])]
            points[key] = (row["Timestamps"][0], row["Values"][0])
        if namespace == "AWS/EBS":
            for op in ("Read", "Write"):
                elapsed = points.get("VolumeTotal" + op + "Time")
                ops = points.get("Volume" + op + "Ops")
                if elapsed and ops and elapsed[0] == ops[0] and ops[1] > 0:
                    points["Volume" + op + "LatencyMs"] = (
                        ops[0],
                        1000 * elapsed[1] / ops[1],
                    )
        for key, (stamp, value) in points.items():
            window.emit({key: value}, **{dim: resource})
            window.data[-1]["Timestamp"] = stamp
            if key == "CPUUtilization":
                window.data[-1]["Unit"] = "Percent"
            elif key.endswith("Time"):
                window.data[-1]["Unit"] = "Seconds"
