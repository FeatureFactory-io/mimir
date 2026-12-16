"""Enroll a macOS watcher signing key and bind an isolated AWS configuration to its stack."""

import argparse
import json
import os
import secrets
import shlex
import subprocess
import tempfile
from datetime import UTC, datetime, timedelta
from pathlib import Path

import boto3
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives.serialization.pkcs12 import (
    serialize_key_and_certificates,
)
from cryptography.x509.oid import NameOID

from .workload_identity import ACCOUNT, CLIENT, REGION, ROLE

DIRECTORY = Path.home() / ".local/share/mimir-heimdall-identity"


def certificate(name: str, issuer=None):
    """Build a purpose-specific issuer or a one-year end-entity signing certificate."""
    key = rsa.generate_private_key(public_exponent=65537, key_size=3072)
    subject = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, name)])
    parent, signer = issuer if issuer else (None, key)
    ca = issuer is None
    now = datetime.now(UTC)
    cert = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(parent.subject if parent else subject)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(minutes=5))
        .not_valid_after(now + timedelta(days=730 if ca else 365))
        .add_extension(
            x509.BasicConstraints(ca=ca, path_length=0 if ca else None), critical=True
        )
        .add_extension(
            x509.KeyUsage(True, False, False, False, False, ca, ca, False, False),
            critical=True,
        )
        .add_extension(
            x509.SubjectKeyIdentifier.from_public_key(key.public_key()), critical=False
        )
        .add_extension(
            x509.AuthorityKeyIdentifier.from_issuer_public_key(signer.public_key()),
            critical=False,
        )
    )
    return cert.sign(signer, hashes.SHA256()), key


def enroll(directory: Path, helper: Path) -> None:
    """Import a nonextractable leaf into Keychain, retaining only public PEM files on disk."""
    if any((directory / name).exists() for name in ("watcher.pem", "issuer.pem")):
        raise FileExistsError(directory)
    if not helper.is_file():
        raise FileNotFoundError(helper)
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    issuer = certificate("Mimir Heimdall Watcher Issuer")
    leaf, key = certificate(CLIENT, issuer)
    password = secrets.token_urlsafe(32)
    bundle = serialize_key_and_certificates(
        b"Mimir Heimdall Watcher",
        key,
        leaf,
        None,
        serialization.BestAvailableEncryption(password.encode()),
    )
    with tempfile.NamedTemporaryFile(suffix=".p12") as transfer:
        transfer.write(bundle)
        transfer.flush()
        result = subprocess.run(
            [
                "security",
                "import",
                transfer.name,
                "-f",
                "pkcs12",
                "-k",
                str(Path.home() / "Library/Keychains/login.keychain-db"),
                "-P",
                password,
                "-T",
                str(helper),
                "-x",
            ],
            capture_output=True,
            check=False,
        )
        if result.returncode:
            raise RuntimeError(
                "Keychain import failed: " + result.stderr.decode()[:200]
            )
    for name, cert in (("issuer", issuer[0]), ("watcher", leaf)):
        (directory / f"{name}.pem").write_bytes(
            cert.public_bytes(serialization.Encoding.PEM)
        )


def bind(directory: Path, helper: Path) -> None:
    """Write a credential-process profile containing public references and no AWS secrets."""
    session = boto3.Session(region_name=REGION)
    if session.client("sts").get_caller_identity()["Account"] != ACCOUNT:
        raise ValueError("Unexpected AWS account")
    stack = session.client("cloudformation").describe_stacks(
        StackName="MimirHeimdallIdentity"
    )["Stacks"][0]
    values = {o["OutputKey"]: o["OutputValue"] for o in stack["Outputs"]}
    if values["RoleArn"] != f"arn:aws:iam::{ACCOUNT}:role/{ROLE}":
        raise ValueError("Unexpected role")
    certificate = x509.load_pem_x509_certificate(
        (directory / "watcher.pem").read_bytes()
    )
    selector = directory / "selector.json"
    selector.write_text(
        json.dumps(
            [{"Key": "x509Serial", "Value": format(certificate.serial_number, "X")}]
        )
    )
    command = [
        str(helper),
        "credential-process",
        "--cert-selector",
        "file://" + str(selector),
        "--trust-anchor-arn",
        values["AnchorArn"],
        "--profile-arn",
        values["ProfileArn"],
        "--role-arn",
        values["RoleArn"],
        "--session-duration",
        "3600",
    ]
    (directory / "config").write_text(
        "[profile heimdall]\nregion = "
        + REGION
        + "\ncredential_process = "
        + shlex.join(command)
        + "\n"
    )


if __name__ == "__main__":
    os.umask(0o077)
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument("action", choices=["enroll", "bind"])
    args.add_argument("--directory", type=Path, default=DIRECTORY)
    args.add_argument("--helper", type=Path, default=DIRECTORY / "aws_signing_helper")
    options = args.parse_args()
    (enroll if options.action == "enroll" else bind)(
        options.directory.resolve(), options.helper.resolve()
    )
