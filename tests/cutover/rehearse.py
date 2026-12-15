"""Exercise actual PostgreSQL ACLs, a Django migration, fencing and fresh copy."""

import os
import subprocess
import socket
import time
import requests
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

import psycopg
from psycopg import sql

from scripts.cutover.controller import Release
from scripts.cutover.database import Databases, database_name, for_database, role


def url(user, db):
    return f"postgresql://{user}:synthetic@127.0.0.1:{os.environ['DRILL_PORT']}/{db}?sslmode=verify-full&sslrootcert={os.environ['DRILL_CA']}"


def django(db_url, *cmd):
    env = {
        **os.environ,
        "DATABASE_URL": db_url,
        "MIMIR_ENV": "dev",
        "DJANGO_SETTINGS_MODULE": "mimir.settings.dev",
    }
    subprocess.run(
        [sys.executable, "manage.py", *cmd],
        env=env,
        check=True,
        stdout=subprocess.DEVNULL,
    )


def bootstrap():
    with psycopg.connect(url("postgres", "postgres"), autocommit=True) as admin:
        for name in ("writer", "stage", "reader", "controller"):
            admin.execute(
                sql.SQL("CREATE ROLE {} LOGIN PASSWORD 'synthetic'").format(
                    sql.Identifier(name)
                )
            )
        admin.execute("ALTER ROLE controller CREATEDB")
        admin.execute("GRANT writer,stage,pg_signal_backend TO controller")
        admin.execute("CREATE DATABASE mimir OWNER writer")
        admin.execute("CREATE DATABASE mimir_control OWNER controller")
        admin.execute("CREATE DATABASE mimir_stage_parking OWNER stage")
        admin.execute("REVOKE ALL ON DATABASE mimir_stage_parking FROM PUBLIC")
        for name in ("mimir", "mimir_control"):
            admin.execute(
                sql.SQL("REVOKE ALL ON DATABASE {} FROM PUBLIC").format(
                    sql.Identifier(name)
                )
            )
    django(url("writer", "mimir"), "migrate", "--noinput")
    django(url("writer", "mimir"), "loaddata", "tests/fixtures/e2e_seed.json")
    django(
        url("writer", "mimir"),
        "shell",
        "-c",
        "from django.contrib.auth.models import User; from rest_framework.authtoken.models import Token; "
        "from accounts.models import UserEmailVerification; "
        "from django.contrib.sessions.backends.db import SessionStore; "
        "u=User.objects.get(pk=1); Token.objects.create(user=u); "
        "UserEmailVerification.objects.update_or_create(user=u,defaults={'verification_token':'drill-only'}); "
        "s=SessionStore(); s['synthetic']=True; s.save()",
    )
    with psycopg.connect(url("writer", "mimir")) as c:
        c.execute("CREATE TABLE release_drill(id serial primary key, value text)")
        c.execute("INSERT INTO release_drill(value) VALUES ('original')")


class Hosted:
    """Simulate only cloud boundaries, retain live PostgreSQL and candidate Django."""

    def __init__(self):
        self.routes = [
            {"CNAME": "old", "EnvironmentId": "blue", "VersionLabel": "old"},
            {"CNAME": "new", "EnvironmentId": "green", "VersionLabel": "idle"},
        ]
        self.bindings = {
            "green": {
                "DATABASE_URL": url("stage", "mimir_stage_parking"),
                "MIMIR_RELEASE_MODE": "staging",
                "MIMIR_GIT_REVISION": "park",
            },
            "blue": {
                "DATABASE_URL": url("writer", "mimir"),
                "MIMIR_GIT_REVISION": "old",
                "MIMIR_RELEASE_MODE": "live",
            },
        }
        self.notice = False
        self.fail = None

    def prove_source(self, slot, url, revision):
        assert self.settings(slot)["MIMIR_GIT_REVISION"] == revision
        with psycopg.connect(url) as c:
            assert c.execute("SELECT current_database(),current_user").fetchone() == (
                database_name(url),
                role(url),
            )

    def power(self, *args):
        pass

    def staged_journey(self, slot):
        """Exercise production middleware, concrete login, session DB and dashboard over HTTP."""
        cfg = self.settings(slot)
        with tempfile.TemporaryDirectory() as work:
            env = {
                **os.environ,
                "PYTHONPATH": os.pathsep.join([work, os.getcwd()]),
                "DATABASE_URL": cfg["DATABASE_URL"],
                "DJANGO_SETTINGS_MODULE": "mimir.settings.prod",
                "DJANGO_SECRET_KEY": "drill-signing",
                "MIMIR_STAGE_KEY": "local-drill-only",
                "MIMIR_EXPECT_ROLE": role(cfg["DATABASE_URL"]),
                "MIMIR_EXPECT_DB": database_name(cfg["DATABASE_URL"]),
                "MIMIR_RELEASE_MODE": "staging",
                "MIMIR_GIT_REVISION": cfg["MIMIR_GIT_REVISION"],
            }
            with socket.socket() as sock:
                sock.bind(("127.0.0.1", 0))
                port = sock.getsockname()[1]
            probe_client = requests.Session()
            probe_client.trust_env = False
            root = f"http://localhost:{port}"
            process = subprocess.Popen(
                [
                    sys.executable,
                    "manage.py",
                    "runserver",
                    f"127.0.0.1:{port}",
                    "--noreload",
                ],
                env=env,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            try:
                for _ in range(60):
                    if process.poll() is not None:
                        raise RuntimeError("Local staged web server failed")
                    try:
                        if (
                            probe_client.get(root + "/health/", timeout=2).status_code
                            == 200
                        ):
                            break
                    except requests.ConnectionError:
                        pass
                    time.sleep(0.2)
                for path in (
                    "/auth/user/login/",
                    "/api/feedback/report/",
                    "/dashboard/",
                ):
                    assert probe_client.get(root + path, timeout=4).status_code == 503
                result = probe_client.get(root + "/__cutover__/probe", timeout=5)
                assert result.status_code == 200, (
                    result.status_code,
                    result.text[:180],
                )
                assert result.json()["revision"] == cfg["MIMIR_GIT_REVISION"]
                subprocess.run(
                    [
                        sys.executable,
                        "-c",
                        f"from scripts.cutover.stage_smoke import main; main({port})",
                    ],
                    env=env,
                    check=True,
                )
            finally:
                process.terminate()
                process.wait(timeout=15)

    def intake_receipt(self, *args):
        return {"local_drill": list(args)}

    def slots(self):
        return tuple(self.routes)

    def settings(self, slot):
        return self.bindings[slot["EnvironmentId"]]

    def backup(self, path, *args):
        assert path.stat().st_size > 1024
        return {"archive_bytes": path.stat().st_size}

    def publish_bundle(self, *args):
        pass

    def migrate(self, image, target, key):
        if self.fail == "migrate" and "mimir_live_" in target:
            raise ValueError("injected migration failure")
        if not os.getenv("DRILL_APP_IMAGE"):
            django(target, "migrate", "--noinput")
            django(target, "migrate", "--check")
            return
        uri = (
            f"postgresql://{role(target)}:synthetic@127.0.0.1:5432/{database_name(target)}"
            "?sslmode=verify-full&sslrootcert=/etc/pki/mimir-rds/ca.pem"
        )
        params = {
            "DATABASE_URL": uri,
            "MIMIR_ENV": "prod",
            "MIMIR_RELEASE_MODE": "verify",
            "DJANGO_SECRET_KEY": "migration-drill",
            "AWS_EC2_METADATA_DISABLED": "true",
        }
        cmd = [
            "docker",
            "run",
            "--rm",
            "--pull=never",
            "--network",
            "container:" + os.environ["DRILL_CONTAINER"],
            "--mount",
            "type=bind,source="
            + os.environ["DRILL_CA"]
            + ",target=/etc/pki/mimir-rds/ca.pem,readonly",
            "--entrypoint",
            "python",
        ]
        for key in params:
            cmd.extend(["-e", key])
        for step in ("--noinput", "--check"):
            subprocess.run(
                [*cmd, os.environ["DRILL_APP_IMAGE"], "manage.py", "migrate", step],
                check=True,
                env={**os.environ, **params},
                stdout=subprocess.DEVNULL,
            )

    def bind(self, slot, label, rev, target, mode, key, settings):
        slot["VersionLabel"] = label
        self.bindings[slot["EnvironmentId"]] = {
            "DATABASE_URL": target,
            "MIMIR_RELEASE_MODE": mode,
            "MIMIR_GIT_REVISION": rev,
        }

    def probe(self, base, rev, target, mode):
        if (
            self.fail == "after-switch"
            and base.startswith("https://")
            and mode == "verify"
        ):
            raise ValueError("injected public probe failure after switch")
        slot = next(
            (r for r in self.routes if base == "http://" + r["CNAME"]), self.routes[0]
        )
        binding = self.settings(slot)
        assert (
            database_name(binding["DATABASE_URL"]),
            binding["MIMIR_GIT_REVISION"],
            binding["MIMIR_RELEASE_MODE"],
        ) == (target, rev, mode)
        with psycopg.connect(binding["DATABASE_URL"]) as c:
            assert c.execute("SELECT current_database(),current_user").fetchone() == (
                target,
                role(binding["DATABASE_URL"]),
            )

    def maintenance(self, enabled):
        self.notice = enabled

    def swap(self, old, new):
        self.routes.reverse()

    def until(self, check, reason):
        assert check(), reason


def exercise():
    bootstrap()
    args = tuple(
        url(u, d)
        for u, d in (
            ("controller", "mimir_control"),
            ("writer", "mimir"),
            ("stage", "mimir"),
            ("reader", "mimir"),
        )
    )
    db = Databases(*args)
    try:
        Databases(*args)
    except RuntimeError:
        pass
    else:
        raise AssertionError("overlapping controller admitted")
    with psycopg.connect(db.writer) as unsettled:
        unsettled.execute("INSERT INTO release_drill(value) VALUES ('must roll back')")
        try:
            db.fence("mimir", 0.15)
        except RuntimeError as error:
            assert "drain deadline" in str(error)
        else:
            raise AssertionError("accepted an unresolved transaction")
        unsettled.rollback()
        db.connection_gate("mimir", True)
    django(
        db.writer,
        "shell",
        "-c",
        "from methodology.models import Playbook,Workflow,ProcessImprovementProposal; "
        "b=Playbook.objects.create(name='Drill',author_id=1); Workflow.objects.create(name='Deploy',playbook=b); "
        "ProcessImprovementProposal.objects.create(title='Drill',playbook=b,status='processing_galdr')",
    )
    try:
        db.fence("mimir", 2)
    except RuntimeError as error:
        assert "Galdr" in str(error)
    else:
        raise AssertionError("copied an in-flight external review")
    db.connection_gate("mimir", True)
    with psycopg.connect(db.writer) as c:
        c.execute(
            "UPDATE methodology_processimprovementproposal SET status='reviewed' WHERE title='Drill'"
        )
    host = Hosted()
    release = Release(db, host)
    with psycopg.connect(db.writer) as seed:
        assert seed.execute(
            "SELECT ssl FROM pg_stat_ssl WHERE pid=pg_backend_pid()"
        ).fetchone() == (True,)
        source_session = seed.execute(
            "SELECT session_key FROM django_session"
        ).fetchone()[0]
    try:
        psycopg.connect(for_database(db.stage, "mimir")).close()
    except psycopg.OperationalError as error:
        assert "permission denied" in str(error)
    else:
        raise AssertionError("stage principal connected to serving database")
    image = "example/mimir@sha256:" + "a" * 64
    with tempfile.TemporaryDirectory() as d:
        bundle = Path(d) / "bundle.zip"
        with ZipFile(bundle, "w") as z:
            z.writestr("docker-compose.yml", f"services: {{web: {{image: '{image}'}}}}")
        with patch("scripts.cutover.controller.requests.get") as get:
            from unittest.mock import Mock

            def external_get(path, **_):
                if path.endswith("/health/"):
                    return Mock(
                        status_code=200,
                        json=lambda: {
                            "status": "healthy",
                            "revision": host.settings(host.slots()[0])[
                                "MIMIR_GIT_REVISION"
                            ],
                        },
                    )
                return Mock(status_code=503)

            get.side_effect = external_get
            expected_rows = [("original",)]
            for label in ("failure", "after-switch", "success", "second"):
                expected_rows.append((label,))
                release.stage(label, label, image, bundle)
                _, data = release.journal.load(label)
                with psycopg.connect(for_database(db.stage, data["stage"])) as c:
                    for table in (
                        "django_session",
                        "authtoken_token",
                        "accounts_useremailverification",
                    ):
                        if table == "django_session":
                            # The SSM synthetic sign-in may leave an unrelated new session.
                            assert not c.execute(
                                "SELECT EXISTS(SELECT FROM django_session WHERE session_key=%s)",
                                (source_session,),
                            ).fetchone()[0]
                        else:
                            assert c.execute(
                                sql.SQL("SELECT count(*) FROM {}").format(
                                    sql.Identifier(table)
                                )
                            ).fetchone() == (0,)
                    c.execute(
                        "INSERT INTO release_drill(value) VALUES ('staging only')"
                    )
                    assert c.execute(
                        "SELECT count(*) FROM auth_user WHERE password<>'!'"
                    ).fetchone() == (0,)
                with psycopg.connect(for_database(db.writer, data["source"])) as c:
                    c.execute("INSERT INTO release_drill(value) VALUES (%s)", (label,))
                host.fail = {"failure": "migrate", "after-switch": "after-switch"}.get(
                    label
                )
                if host.fail:
                    try:
                        release.promote(label, 180, 5)
                    except ValueError as e:
                        assert "injected" in str(e)
                    else:
                        raise AssertionError("failed migration was promoted")
                    if release.journal.load(label)[0] != "aborted":
                        release.abort(label)
                    assert not host.notice
                else:
                    if label == "second":
                        original_bind = host.bind

                        def interrupted(slot, label, rev, target, mode, key, settings):
                            if mode == "live":
                                raise ConnectionError(
                                    "simulated runner loss after write intent"
                                )
                            return original_bind(
                                slot, label, rev, target, mode, key, settings
                            )

                        with patch.object(host, "bind", interrupted):
                            try:
                                release.promote(label, 180, 5)
                            except ConnectionError:
                                pass
                            else:
                                raise AssertionError(
                                    "missing forward-recovery interruption"
                                )
                        assert (
                            host.notice
                            and release.journal.load(label)[0] == "writes-may-be-open"
                        )
                        try:
                            release.abort(label)
                        except RuntimeError:
                            pass
                        else:
                            raise AssertionError("unsafe reverse after write intent")
                        release.finish(label)
                    else:
                        release.promote(label, 180, 5)
                    assert (
                        release.journal.load(label)[0] == "released" and not host.notice
                    )
                    with psycopg.connect(for_database(db.writer, data["fresh"])) as c:
                        assert (
                            c.execute(
                                "SELECT value FROM release_drill ORDER BY id"
                            ).fetchall()
                            == expected_rows
                        )
                    release.reconcile(label)
                    try:
                        release.abort(label)
                    except RuntimeError:
                        pass
                    else:
                        raise AssertionError("discarded writes after release")
    if os.getenv("DRILL_APP_IMAGE"):
        subprocess.run(
            ["bash", "tests/cutover/hosted-image.sh"],
            check=True,
            env={**os.environ, "DRILL_STAGE": data["stage"]},
        )
    db.conn.close()
    print(
        "PASS: real PG16 + Django migration, private staging, lock contention, frozen copy, rollback, latest writes and staging exclusion"
    )


if __name__ == "__main__":
    exercise()
