"""Verify a bounded private fault carries a local recovery path before the stop."""
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]


def test_drill_documents_with_each_fault_arm_fallback_before_stop():
    import re
    template = yaml.safe_load((ROOT / "infra/operations/qualification-drill-faults.yaml").read_text())
    resources = template["Resources"]
    for name, host, stop in (("ListenerFault","i-0e7f4671fcff0dffa","systemctl stop mimir-cutover-listener.service"),
                             ("WebFault","i-06d1513b2028ffa48",'docker stop --time 10 "$web"')):
        content = resources[name]["Properties"]["Content"]
        command, = content["mainSteps"][0]["inputs"]["runCommand"]
        assert set(content["parameters"]) == {"Trial"}
        assert re.fullmatch(content["parameters"]["Trial"]["allowedPattern"], "662fae63-ab0b-47ed-8f29-b5c96d98db54")
        assert not re.fullmatch(content["parameters"]["Trial"]["allowedPattern"], "x; whoami")
        assert host in command
        assert command.index("systemd-run") < command.index("systemctl is-active --quiet") if name == "WebFault" else True
        assert command.index("systemd-run") < command.index(stop)
        assert "--on-active=20min" in command
