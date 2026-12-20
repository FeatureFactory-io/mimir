from pathlib import Path


def test_worker_template_with_certificate_reader_preserves_recovery_policy_context():
    template=Path("infra/operations/heimdall-worker.yaml").read_text()
    before,recovery=template.split("RoleName: MimirHeimdallQualificationRecovery",1)
    assert "delivery/verified/e-nqpq6zmmpb/" in before
    assert "s3:prefix" not in recovery.split("  Worker:",1)[0]
