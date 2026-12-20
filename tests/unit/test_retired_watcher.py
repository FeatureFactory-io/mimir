"""Regression coverage for the retired workstation identity."""

from scripts.operations.workload_identity import DOCUMENT, template


def test_template_with_retired_watcher_disables_both_issuance_resources() -> None:
    resources = template("test-public-issuer")["Resources"]
    assert resources["Anchor"]["Properties"]["Enabled"] is False
    assert resources["SessionProfile"]["Properties"]["Enabled"] is False
    assert resources["Sampler"]["Properties"]["Name"] == DOCUMENT
