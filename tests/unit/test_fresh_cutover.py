"""Release invariants exercised against real PostgreSQL by the isolated rehearsal."""


import pytest

from scripts.cutover.database import database_name, for_database, release_databases
from scripts.cutover.aws import resolve_roles


def test_release_databases_are_distinct_stable_and_scoped():
    stage, fresh = release_databases("v1-r42")
    assert stage != fresh
    assert release_databases("v1-r42") == (stage, fresh)
    assert release_databases("v1-r43") != (stage, fresh)
    assert "secret" not in database_name("postgresql://app:secret@db:5432/mimir")
    assert for_database(
        "postgresql://app:s%40fe@db:5432/mimir?sslmode=require", fresh
    ).endswith(f"/{fresh}?sslmode=require")


def test_resolve_roles_compares_both_slots_with_exact_origin():
    envs = [
        {"EnvironmentName": "mimir-prod", "CNAME": "other.example", "Status": "Ready"},
        {
            "EnvironmentName": "mimir-idle",
            "CNAME": "serving.example",
            "Status": "Ready",
        },
    ]
    assert resolve_roles(envs, "serving.example") == (envs[1], envs[0])
    for origin in ("serving", "absent.example"):
        with pytest.raises(ValueError):
            resolve_roles(envs, origin)
    with pytest.raises(ValueError):
        resolve_roles([envs[1], envs[1]], "serving.example")


def test_runtime_bind_separates_eb_configuration_and_version_requests():
    from unittest.mock import Mock
    from scripts.cutover.aws import Hosting

    host = Hosting.__new__(Hosting)
    slot = {
        "EnvironmentId": "e-private",
        "EnvironmentName": "mimir-idle",
        "VersionLabel": "before",
    }
    host.eb = Mock()
    host.wait_ready = Mock()
    effective = {}

    def observe_mutation(**params):
        if "OptionSettings" in params:
            effective.update(
                {
                    setting["OptionName"]: setting["Value"]
                    for setting in params["OptionSettings"]
                }
            )

    host.eb.update_environment.side_effect = observe_mutation
    host.settings = Mock(return_value=effective)
    host.eb.describe_environments.return_value = {
        "Environments": [{"VersionLabel": "after"}]
    }
    live = {
        "DJANGO_SECRET_KEY": "production-signing",
        "GITHUB_TOKEN": "production-tracker",
        "ANTHROPIC_API_KEY": "production-review",
    }
    host.bind(
        slot,
        "after",
        "rev",
        "postgresql://stage@example/mimir_stage_check",
        "staging",
        "scoped-stage",
        live,
    )
    config, version = host.eb.update_environment.call_args_list
    assert (
        "VersionLabel" not in config.kwargs and "OptionSettings" not in version.kwargs
    )
    assert effective["MIMIR_STAGE_KEY"] == "scoped-stage"
    assert effective["DJANGO_SECRET_KEY"] not in {"scoped-stage", "production-signing"}
    assert effective["GITHUB_TOKEN"] == effective["ANTHROPIC_API_KEY"] == ""
    assert effective["BUG_REPORT_DRY_RUN"] == "true"


def test_intake_receipt_rejects_wrong_source_or_expired_evidence(monkeypatch):
    import json
    import time
    from scripts.cutover.aws import Hosting

    receipt = {
        "release": "r1",
        "source": "mimir",
        "state": "paused",
        "at": time.time(),
        "operator": "drill",
        "checkpoints": dict.fromkeys(
            (
                "galdr",
                "mcp_clients",
                "timed_jobs",
                "webhooks",
                "feedback_delivery",
                "direct_sql",
            ),
            "fixture",
        ),
    }
    monkeypatch.setenv("CUTOVER_INTAKE_RECEIPT", json.dumps(receipt))
    assert Hosting.intake_receipt("r1", "mimir", "paused") == receipt
    with pytest.raises(ValueError):
        Hosting.intake_receipt("r2", "mimir", "paused")
    receipt["at"] = 0
    monkeypatch.setenv("CUTOVER_INTAKE_RECEIPT", json.dumps(receipt))
    with pytest.raises(ValueError):
        Hosting.intake_receipt("r1", "mimir", "paused")
