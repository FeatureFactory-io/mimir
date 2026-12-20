from scripts.operations import workload_identity as identity


def test_sampler_only_accepts_bounded_data_parameters():
    document = identity.sampler()
    assert set(document["parameters"]) == {"WindowEnd", "IncludeDatabase"}
    assert document["parameters"]["IncludeDatabase"]["allowedValues"] == ["yes", "no"]
    assert document["parameters"]["WindowEnd"]["allowedPattern"] == "^[0-9]{10}$"


def test_role_cannot_run_arbitrary_shell_documents():
    statements = identity.policy()["Statement"]
    commands = [s for s in statements if "ssm:SendCommand" in s["Action"]]
    assert len(commands) == 2
    assert any(
        "document/MimirHeimdallPOSReadOnly" in str(s["Resource"]) for s in commands
    )
    assert all(
        "AWS-RunShellScript" not in str(s) and s["Resource"] != "*" for s in commands
    )


def test_runner_config_excludes_personal_credentials(tmp_path):
    from scripts.operations.install_event_watcher import identity_environment

    config = tmp_path / "config"
    config.write_text("[profile heimdall]\n")
    env = identity_environment(tmp_path)
    assert env["AWS_CONFIG_FILE"] == str(config)
    assert env["AWS_SHARED_CREDENTIALS_FILE"] == "/dev/null"
    assert env["AWS_PROFILE"] == "heimdall"
    assert env["AWS_EC2_METADATA_DISABLED"] == "true"
    assert env["AWS_ACCESS_KEY_ID"] == ""


def test_expiry_warning_precedes_end_of_certificate():
    from datetime import UTC, datetime, timedelta
    from types import SimpleNamespace

    now = datetime.now(UTC)
    assert (
        identity.days_remaining(
            SimpleNamespace(not_valid_after_utc=now + timedelta(days=29, hours=23)), now
        )
        == 29
    )
    rule = identity.template("public certificate")["Resources"]["Expiry"]["Properties"]
    assert rule["Threshold"] == 30
    assert rule["AlarmActions"] == rule["OKActions"]


def test_installer_with_legacy_bootstrap_call_leaves_cloud_lanes_in_place(tmp_path,monkeypatch,capsys):
    from scripts.operations import install_event_watcher as installer

    monkeypatch.setenv("HOME",str(tmp_path))
    installer.main()
    assert "cloud" in capsys.readouterr().out.lower()
    assert not list(tmp_path.iterdir())
