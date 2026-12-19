"""Exercise release-bundled RDS trust provisioning against an empty host directory."""

import subprocess
from pathlib import Path


def test_prebuild_with_empty_trust_directory_installs_regional_ca(tmp_path: Path) -> None:
    """The first and second invocation must install the same readable trust bundle."""
    hook = Path(".platform/hooks/prebuild/01_install_rds_ca.sh")
    bundle = Path(".platform/certs/us-east-1-bundle.pem")
    for _ in range(2):
        subprocess.run(["bash", str(hook), str(tmp_path)], check=True)
        installed = tmp_path / "ca.pem"
        assert installed.read_bytes() == bundle.read_bytes()
        assert installed.stat().st_mode & 0o777 == 0o644
        subprocess.run(["openssl", "x509", "-in", str(installed), "-noout"], check=True)
