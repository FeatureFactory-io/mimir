import pytest
from scripts.operations.build_disposition import (
    BUILD,
    SKIP,
    WORKFLOW,
    WORKFLOW_BLOB,
    build_receipt,
)

RUN = dict(
    id=42,
    run_attempt=1,
    repository={"id": 1067951860},
    path=WORKFLOW,
    status="completed",
    conclusion="success",
    head_sha="a" * 40,
    event="workflow_dispatch",
)
JOBS = [
    dict(
        id=i,
        name=n,
        run_id=42,
        run_attempt=1,
        head_sha=RUN["head_sha"],
        status="completed",
        conclusion="success" if n in BUILD else "skipped",
    )
    for i, n in enumerate(sorted(BUILD | SKIP), 1)
]


def test_build_receipt_with_complete_build_and_skipped_deploy_records_build_only():
    assert build_receipt(42, 1, RUN, WORKFLOW_BLOB, JOBS)["state"] == "build-only"


@pytest.mark.parametrize(
    "jobs",
    [
        JOBS[:-1],
        JOBS + [JOBS[0]],
        [*JOBS[:-1], JOBS[-1] | {"run_attempt": 2}],
        [*JOBS[:-1], JOBS[-1] | {"conclusion": "failure"}],
        [j | {"conclusion": "success"} for j in JOBS],
    ],
)
def test_build_receipt_with_unmatched_graph_leaves_investigation_pending(jobs):
    assert build_receipt(42, 1, RUN, WORKFLOW_BLOB, jobs) is None


def test_build_receipt_with_different_workflow_content_or_project_refuses():
    assert build_receipt(42, 1, RUN, "b" * 40, JOBS) is None
    with pytest.raises(ValueError):
        build_receipt(42, 1, RUN | {"repository": {"id": 9}}, WORKFLOW_BLOB, JOBS)
