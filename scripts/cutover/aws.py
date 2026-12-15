"""Adapters for Mimir's qualified Elastic Beanstalk and CloudFront release target."""

from __future__ import annotations

import hashlib
import json
import os
import re
import secrets
import shlex
import subprocess
import time
from pathlib import Path

import boto3
import requests

from scripts.operations.production_watch import DISTRIBUTION, HOST, serving_slot
from .database import RDS_TRUST_DIR, database_name, role

NS = "aws:elasticbeanstalk:application:environment"
PROBE = "/__cutover__/probe"
MAINTENANCE_KEY = "planned-maintenance"


def resolve_roles(environments: list[dict], origin: str) -> tuple[dict, dict]:
    """Require an exact default origin match and two stable, distinct physical slots."""
    names = {e["EnvironmentName"] for e in environments}
    serving = [e for e in environments if e["CNAME"] == origin]
    if (
        names != {"mimir-idle", "mimir-prod"}
        or len(environments) != 2
        or len(serving) != 1
        or any(e["Status"] != "Ready" for e in environments)
    ):
        raise ValueError("Unqualified or changing EB role mapping")
    return serving[0], next(e for e in environments if e != serving[0])


class Hosting:
    """Operate the current qualified distribution and verify every environment update."""

    def __init__(self):
        self.session = boto3.Session(region_name="us-east-1")
        self.eb = self.session.client("elasticbeanstalk")
        self.cf = self.session.client("cloudfront")
        self.kvs = self.session.client(
            "cloudfront-keyvaluestore", region_name="us-east-1"
        )
        self.s3 = self.session.client("s3")
        self.store = os.environ["MIMIR_MAINTENANCE_KVS_ARN"]
        self.bucket = os.environ["S3_BACKUP_BUCKET"]

    def slots(self) -> tuple[dict, dict]:
        cfg = self.cf.get_distribution(Id=DISTRIBUTION)["Distribution"][
            "DistributionConfig"
        ]
        envs = self.eb.describe_environments(
            ApplicationName="mimir", EnvironmentNames=["mimir-prod", "mimir-idle"]
        )["Environments"]
        bound = serving_slot(cfg, envs)
        return resolve_roles(envs, bound["CNAME"])

    def settings(self, slot: dict) -> dict[str, str]:
        cfg = self.eb.describe_configuration_settings(
            ApplicationName="mimir", EnvironmentName=slot["EnvironmentName"]
        )
        deployed = [
            record
            for record in cfg["ConfigurationSettings"]
            if record.get("DeploymentStatus") == "deployed"
        ]
        if len(deployed) != 1:
            raise RuntimeError("Ambiguous effective EB configuration")
        return {
            r["OptionName"]: r.get("Value", "")
            for r in deployed[0]["OptionSettings"]
            if r["Namespace"] == NS
        }

    def power(self, live: dict, idle: dict, action: str) -> None:
        """Use the proven physical idle identity; legacy shared bindings require bootstrap."""
        if action == "start":
            idle_url = self.settings(idle).get("DATABASE_URL")
            if self.settings(idle).get("MIMIR_RELEASE_MODE") not in {
                "live",
                "verify",
                "staging",
            }:
                raise RuntimeError(
                    "Upgrade the legacy idle runtime on synthetic parking data first"
                )
            if not idle_url or database_name(idle_url) == database_name(
                self.settings(live)["DATABASE_URL"]
            ):
                raise RuntimeError(
                    "Legacy shared idle binding: isolate the idle environment before waking it"
                )
        env = {
            **os.environ,
            "EB_APP": "mimir",
            "EB_ENV_A": "mimir-prod",
            "EB_ENV_B": "mimir-idle",
            "CUTOVER_LIVE_CNAME": live["CNAME"],
            "CUTOVER_IDLE_ID": idle["EnvironmentId"],
        }
        subprocess.run(
            ["bash", "scripts/eb_idle_power.sh", action], env=env, check=True
        )

    def staged_journey(self, slot: dict) -> None:
        """Run the exact deployed candidate, keeping all tester secrets on EB loopback."""
        command = """set -eu
set -- $(docker ps --filter label=com.docker.compose.service=web --format '{{.ID}}')
test "$#" -eq 1
container="$1"
docker exec "$container" python -m scripts.cutover.stage_smoke
before=$(docker inspect -f '{{.State.StartedAt}}' "$container")
docker restart "$container" >/dev/null
after=$(docker inspect -f '{{.State.StartedAt}}' "$container")
test "$before" != "$after"
for attempt in $(seq 1 60); do
  if docker exec "$container" python -c 'import urllib.request; urllib.request.urlopen("http://localhost:8000/health/",timeout=2).read()' >/dev/null 2>&1; then break; fi
  sleep 2
done
docker exec "$container" python -m scripts.cutover.stage_smoke"""
        self._run_on_web_instances(slot, command)

    def prove_source(self, slot: dict, url: str, revision: str) -> None:
        """Check current_database/current_user in every running serving web container."""
        target = hashlib.sha256(
            (database_name(url) + "|" + role(url) + "|" + revision).encode()
        ).hexdigest()
        check = (
            "from django.db import connection; import os,hashlib; "
            "c=connection.cursor();c.execute('SELECT current_database(),current_user');"
            "observed='|'.join((*c.fetchone(),os.environ['MIMIR_GIT_REVISION']));"
            f"\nif hashlib.sha256(observed.encode()).hexdigest()!={target!r}: raise RuntimeError('Serving runtime identity mismatch')"
        )
        command = (
            "set -eu\nset -- $(docker ps --filter label=com.docker.compose.service=web --format '{{.ID}}')"
            '\ntest "$#" -eq 1\ndocker exec "$1" python manage.py shell -c '
            + shlex.quote(check)
        )
        self._run_on_web_instances(slot, command)

    def _run_on_web_instances(self, slot: dict, command: str) -> None:
        instances = self.eb.describe_environment_resources(
            EnvironmentId=slot["EnvironmentId"]
        )["EnvironmentResources"]["Instances"]
        if not instances:
            raise RuntimeError("No qualified web instances")
        ids = [instance["Id"] for instance in instances]
        client = self.session.client("ssm")
        result = client.send_command(
            InstanceIds=ids,
            DocumentName="AWS-RunShellScript",
            Parameters={"commands": [command], "executionTimeout": ["240"]},
            TimeoutSeconds=240,
        )
        command_id = result["Command"]["CommandId"]
        for instance in ids:
            client.get_waiter("command_executed").wait(
                CommandId=command_id,
                InstanceId=instance,
                WaiterConfig={"Delay": 4, "MaxAttempts": 65},
            )

    @staticmethod
    def intake_receipt(label: str, source: str, state: str) -> dict:
        """Require current, attributable checkpoints for each external producer."""
        receipt = json.loads(os.environ["CUTOVER_INTAKE_RECEIPT"])
        if (receipt.get("release"), receipt.get("source"), receipt.get("state")) != (
            label,
            source,
            state,
        ):
            raise ValueError("Intake receipt release, logical source or state mismatch")
        if not 0 <= time.time() - float(receipt["at"]) <= 1800 or not receipt.get(
            "operator"
        ):
            raise ValueError("Intake receipt expired or unattributed")
        paths = receipt["checkpoints"]
        if not {
            "galdr",
            "mcp_clients",
            "timed_jobs",
            "webhooks",
            "feedback_delivery",
            "direct_sql",
        }.issubset(paths):
            raise ValueError("Missing external writer checkpoint")
        if any(
            not isinstance(value, str) or not value.strip() for value in paths.values()
        ):
            raise ValueError(
                "Record each last accepted event or reason it is inapplicable"
            )
        return receipt

    def publish_bundle(self, label: str, bundle: Path) -> None:
        """Use content-addressed object keys. Existing labels must bind the same bundle."""
        key = (
            "mimir/"
            + label
            + "/"
            + hashlib.sha256(bundle.read_bytes()).hexdigest()
            + ".zip"
        )
        location = {"S3Bucket": os.environ["EB_BUCKET"], "S3Key": key}
        existing = self.eb.describe_application_versions(
            ApplicationName="mimir", VersionLabels=[label]
        )["ApplicationVersions"]
        if existing:
            if existing[0]["SourceBundle"] != location:
                raise ValueError(
                    "Release label already identifies different bundle bytes"
                )
            return
        self.s3.upload_file(str(bundle), location["S3Bucket"], key)
        self.eb.create_application_version(
            ApplicationName="mimir", VersionLabel=label, SourceBundle=location
        )

    def backup(self, path: Path, label: str, phase: str) -> dict:
        """Check bytes actually stored by reading the independent archive back in full."""
        key = f"pre-migrate/{label}/{phase}-{secrets.token_hex(8)}.dump"
        self.s3.upload_file(str(path), self.bucket, key)
        stored = self.s3.get_object(Bucket=self.bucket, Key=key)
        with path.open("rb") as src:
            local = hashlib.file_digest(src, "sha256").hexdigest()
        stream = stored["Body"]
        try:
            digest = hashlib.sha256()
            for chunk in stream.iter_chunks(chunk_size=1024 * 1024):
                digest.update(chunk)
        finally:
            stream.close()
        if local != digest.hexdigest():
            raise RuntimeError("Independent backup readback mismatch")
        return {
            "bucket": self.bucket,
            "key": key,
            "version": stored.get("VersionId"),
            "sha256": local,
        }

    def bind(
        self,
        slot: dict,
        version: str,
        revision: str,
        url: str,
        mode: str,
        key: str,
        production: dict[str, str],
    ) -> None:
        """Configure the qualified private slot first, then deploy and verify its exact label."""
        settings = self._runtime_settings(slot, revision, url, mode, key, production)
        opts = [
            {"Namespace": NS, "OptionName": k, "Value": v} for k, v in settings.items()
        ]
        identity = {"EnvironmentId": slot["EnvironmentId"]}
        self.eb.update_environment(**identity, OptionSettings=opts)
        self.wait_ready(slot)
        effective = self.settings(slot)
        if any(effective.get(k, "") != v for k, v in settings.items()):
            raise RuntimeError(
                "Private database binding was not applied before version deployment"
            )
        if slot["VersionLabel"] != version:
            self.eb.update_environment(**identity, VersionLabel=version)
            self.wait_ready(slot)
        if (
            self.eb.describe_environments(EnvironmentIds=[slot["EnvironmentId"]])[
                "Environments"
            ][0]["VersionLabel"]
            != version
        ):
            raise RuntimeError("EB did not apply the exact candidate release")
        actual = self.settings(slot)
        if any(actual.get(k, "") != v for k, v in settings.items()):
            raise RuntimeError("EB database/release settings readback failed")

    @staticmethod
    def _runtime_settings(
        slot: dict,
        revision: str,
        url: str,
        mode: str,
        key: str,
        production: dict[str, str],
    ) -> dict[str, str]:
        private = mode != "live"
        settings = {
            "DATABASE_URL": url,
            "MIMIR_EXPECT_DB": database_name(url),
            "MIMIR_EXPECT_ROLE": role(url),
            "MIMIR_RELEASE_MODE": mode,
            "MIMIR_STAGE_KEY": key if private else "",
            "MIMIR_GIT_REVISION": revision,
            "MIMIR_DEPLOYMENT_ENV": slot["EnvironmentName"],
            "GALDR_MODEL": production.get("GALDR_MODEL", "claude-sonnet-5-5"),
            "DJANGO_SECRET_KEY": secrets.token_hex(48)
            if private
            else production["DJANGO_SECRET_KEY"],
            "ANTHROPIC_API_KEY": ""
            if private
            else production.get("ANTHROPIC_API_KEY", ""),
            "GITHUB_TOKEN": "" if private else production.get("GITHUB_TOKEN", ""),
            "BUG_REPORT_DRY_RUN": "true"
            if private
            else production.get("BUG_REPORT_DRY_RUN", ""),
        }
        for key in (
            "DJANGO_ALLOWED_HOSTS",
            "CSRF_TRUSTED_ORIGINS",
            "COOKIE_SECURE",
            "GALDR_USE_TARGET_STATE",
            "AWS_SES_REGION_NAME",
            "DEFAULT_FROM_EMAIL",
            "AWS_SES_CONFIGURATION_SET",
            "FRONTEND_URL",
            "GITHUB_BUG_REPO",
        ):
            if key in production:
                settings[key] = production[key]
        return settings

    def wait_ready(self, slot: dict) -> None:
        name = slot["EnvironmentName"]
        self.eb.get_waiter("environment_updated").wait(
            EnvironmentNames=[name], WaiterConfig={"Delay": 10, "MaxAttempts": 100}
        )
        current = self.eb.describe_environments(EnvironmentNames=[name])[
            "Environments"
        ][0]
        if current["Status"] != "Ready" or current["Health"] == "Red":
            raise RuntimeError("EB environment did not become healthy")

    def maintenance(self, enabled: bool) -> None:
        """Set edge switch by compare-and-swap; verify via the ordinary customer hostname."""
        etag = self.kvs.describe_key_value_store(KvsARN=self.store)["ETag"]
        self.kvs.put_key(
            KvsARN=self.store,
            IfMatch=etag,
            Key=MAINTENANCE_KEY,
            Value="on" if enabled else "off",
        )

        def matches():
            r = requests.get(
                "https://" + HOST + "/", timeout=6, headers={"Accept": "text/html"}
            )
            return (
                (r.status_code == 503 and "down for an update" in r.text)
                if enabled
                else r.status_code == 200
            )

        self.until(matches, "customer maintenance state")

    @staticmethod
    def until(predicate, reason: str) -> None:
        for _ in range(45):
            try:
                if predicate():
                    return
            except requests.RequestException, ValueError:
                pass
            time.sleep(3)
        raise RuntimeError("Timed out verifying " + reason)

    def probe(self, base: str, revision: str, db: str, mode: str) -> None:
        digest = hashlib.sha256(db.encode()).hexdigest()

        def matches():
            r = requests.get(base + PROBE, timeout=6, allow_redirects=False)
            return r.status_code == 200 and r.json() == {
                "database_marker": digest,
                "revision": revision,
                "mode": mode,
                "journey": "sign-in",
            }

        self.until(matches, "served revision, logical database and sign-in journey")

    def swap(self, old: dict, new: dict) -> None:
        live, idle = self.slots()
        if (live["EnvironmentId"], idle["EnvironmentId"]) != (
            old["EnvironmentId"],
            new["EnvironmentId"],
        ):
            raise RuntimeError("Role mapping changed before switch")
        self.eb.swap_environment_cnames(
            SourceEnvironmentId=old["EnvironmentId"],
            DestinationEnvironmentId=new["EnvironmentId"],
        )
        self.wait_ready(new)
        if self.slots()[0]["EnvironmentId"] != new["EnvironmentId"]:
            raise RuntimeError("Traffic switch is ambiguous; inspect before retry")

    @staticmethod
    def migrate(image: str, url: str, signing_key: str) -> None:
        """Run one-off migrations and schema checks using the digest-pinned candidate."""
        if not re.fullmatch(
            r"[0-9]{12}\.dkr\.ecr\.us-east-1\.amazonaws\.com/mimir@sha256:[0-9a-f]{64}",
            image,
        ):
            raise ValueError("Candidate image must be a Mimir ECR digest")
        env = {
            **os.environ,
            "DATABASE_URL": url,
            "MIMIR_ENV": "prod",
            "MIMIR_RELEASE_MODE": "verify",
            "AWS_EC2_METADATA_DISABLED": "true",
            "DJANGO_SECRET_KEY": signing_key,
            "MIMIR_EXPECT_DB": database_name(url),
            "MIMIR_EXPECT_ROLE": role(url),
        }
        args = [
            "docker",
            "run",
            "--rm",
            "--network",
            "mimir-cutover-db-only",
            "--mount",
            f"type=bind,source={RDS_TRUST_DIR},target={RDS_TRUST_DIR},readonly",
            "--entrypoint",
            "python",
        ]
        for key in (
            "DATABASE_URL",
            "MIMIR_ENV",
            "MIMIR_RELEASE_MODE",
            "AWS_EC2_METADATA_DISABLED",
            "DJANGO_SECRET_KEY",
            "MIMIR_EXPECT_DB",
            "MIMIR_EXPECT_ROLE",
        ):
            args += ["-e", key]
        base = [*args, image, "manage.py"]
        for cmd in (
            [
                "shell",
                "-c",
                "from mimir.release import verify_database_binding; verify_database_binding()",
            ],
            ["migrate", "--noinput"],
            ["migrate", "--check"],
        ):
            subprocess.run(base + cmd, env=env, check=True)
