"""POS paging thresholds and warning thresholds for the serving service."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Alarm:
    suffix: str
    metric: str
    limit: float
    high: bool = False
    periods: int = 2
    page: bool = True
    missing: str = "notBreaching"


APPLICATION = (
    Alarm("telemetry", "TelemetryHealthy", 1, periods=3, missing="breaching"),
    Alarm("public-journey", "JourneyHealthy", 1),
    Alarm("readiness", "ReadinessHealthy", 1),
    Alarm("host-memory", "HostHeadroomPct", 8),
    Alarm("container-memory", "ContainerHeadroomPct", 8),
    Alarm("disk", "FilesystemFreePct", 8),
    Alarm("inodes", "FilesystemInodesFreePct", 5),
    Alarm("exhaustion", "LowCapacityHoursLeft", 1),
    Alarm("workers", "WorkerAvailabilityPct", 50),
    Alarm("user-errors", "ImpactingErrorRate", 5, True),
    Alarm("user-latency", "UserP95Ms", 2000, True, 3, False),
    Alarm("worker-failures", "WorkerFailures", 0, True, 1, False),
    Alarm("oom", "OOMDelta", 0, True, 1),
    Alarm("capacity-warning", "FilesystemFreePct", 20, periods=3, page=False),
)
DATABASE = (
    Alarm("db-connections", "DBConnectionsUsedPct", 90, True),
    Alarm("galdr-stalled", "GaldrOldestPendingSeconds", 900, True),
    Alarm("db-storage", "FreeStorageSpace", 2 * 1024**3),
    Alarm("db-write-latency", "WriteLatency", 0.05, True, 3, False),
    Alarm("db-read-latency", "ReadLatency", 0.05, True, 3, False),
)


def name(role: str, rule: Alarm) -> str:
    return f"mimir-{role.lower()}-pos-{rule.suffix}"


def accepted(role: str) -> set[str]:
    rules = APPLICATION + (DATABASE if role == "Production" else ())
    return {name(role, r) for r in rules if r.page}


SAMPLER_DOCUMENT = "MimirHeimdallPOSReadOnly"
