"""Format the two owner-visible transitions of the same isolated staging incident."""
from uuid import UUID

MACHINE = "arn:aws:states:us-east-1:411113550285:execution:MimirHeimdallStageIncident:"
BUILD = "arn:aws:codebuild:us-east-1:411113550285:build/mimir-heimdall-worker:"


def owner_message(event: str, execution: str, build: str, phase: str) -> dict[str, str]:
    """Bind a fixed message to the verified staging event and cloud worker.

    :param event: UUID from the original normalized CloudWatch ALARM.
    :param execution: Original staging incident workflow ARN.
    :param build: Independently read interrupted or successful recovery worker ARN.
    :param phase: Durable transition, escalated or recovered.
    :return: Deterministic delivery identity and fixed-format owner message.
    :raises ValueError: For an unbound incident, build or transition.
    """
    if str(UUID(event)) != event or execution != MACHINE+event:
        raise ValueError("Unexpected incident owner")
    if not build.startswith(BUILD) or str(UUID(build[len(BUILD):])) != build[len(BUILD):]:
        raise ValueError("Unexpected staging worker")
    text = {
        "escalated": "The first worker stopped before mitigation. The cloud incident workflow retained the original alarm and owns the retry.",
        "recovered": "The cloud worker recovered the original staging incident and verified the private sign-in and dashboard journey.",
    }
    if phase not in text:
        raise ValueError("Unknown owner notification phase")
    return dict(name=f"stage-{event}-{phase}", event=event, phase=phase,
                subject=f"Mimir isolated staging recovery drill — {phase}",
                body=f"{text[phase]}\n\nIncident {event}\nWorkflow {execution}\nWorker {build}")
