from scripts.operations.cloud_source_watch import historical_promotion

RUN = dict(
    id=33094389426,
    run_attempt=1,
    head_sha="a" * 40,
    path=".github/workflows/promote.yml",
    repository={"id": 1067951860},
    status="completed",
    conclusion="success",
    run_started_at="2026-08-27T16:39:56Z",
    updated_at="2026-12-18T20:01:11Z",
)
JOB = dict(
    id=11,
    name="Promote Idle → Production",
    run_id=RUN["id"],
    run_attempt=1,
    head_sha=RUN["head_sha"],
    status="completed",
    conclusion="success",
    completed_at="2026-08-27T16:41:44Z",
)


def test_historical_promotion_with_later_metadata_edit_records_original_job_completion():
    r = historical_promotion(RUN, [JOB])
    assert (
        r["state"] == "superseded"
        and r["jobs"][0]["completed_at"] == JOB["completed_at"]
    )


def test_historical_promotion_with_uncertain_or_overlapping_execution_keeps_wake_pending():
    for jobs in (
        [],
        [JOB | {"run_attempt": 2}],
        [JOB | {"completed_at": "2026-12-16T01:00:00Z"}],
        [JOB | {"status": "in_progress"}],
        [JOB | {"head_sha": "b" * 40}],
    ):
        assert historical_promotion(RUN, jobs) is None
