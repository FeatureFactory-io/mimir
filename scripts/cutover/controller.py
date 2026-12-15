"""Release sequencing, durable intent journal, abort boundary and forward recovery."""

from __future__ import annotations

import os
import secrets
import signal
import tempfile
import time
from pathlib import Path
from zipfile import ZipFile

import psycopg
import requests
from psycopg.types.json import Jsonb

from .aws import HOST, Hosting
from .database import (
    Databases,
    database_name,
    for_database,
    invariants,
    release_databases,
)


class Journal:
    """One pending stage/promotion across runner deaths; advisory lock serializes actions."""

    def __init__(self, db: Databases):
        self.conn = db.conn
        self.conn.execute("""CREATE TABLE IF NOT EXISTS public.mimir_release_journal(
            label text primary key, phase text not null, evidence jsonb not null)""")
        self.conn.execute("""CREATE TABLE IF NOT EXISTS public.mimir_release_events(
            seq bigint generated always as identity primary key, label text not null,
            phase text not null, observed_at timestamptz not null default now())""")

    def save(self, label: str, phase: str, data: dict) -> None:
        with self.conn.transaction():
            self.conn.execute(
                """INSERT INTO public.mimir_release_journal VALUES (%s,%s,%s)
                ON CONFLICT (label) DO UPDATE SET phase=excluded.phase,evidence=excluded.evidence""",
                (label, phase, Jsonb(data)),
            )
            self.conn.execute(
                "INSERT INTO public.mimir_release_events(label,phase) VALUES (%s,%s)",
                (label, phase),
            )
        print(f"{label}: {phase}", flush=True)

    def load(self, label: str) -> tuple[str, dict]:
        row = self.conn.execute(
            "SELECT phase,evidence FROM public.mimir_release_journal WHERE label=%s",
            (label,),
        ).fetchone()
        if not row:
            raise ValueError("No release record for that EB label")
        return row

    def exclusive(self, label: str) -> None:
        pending = self.conn.execute(
            """SELECT label FROM public.mimir_release_journal WHERE
             label<>%s AND phase NOT IN ('staged','aborted','released','stage-failed')""",
            (label,),
        ).fetchall()
        if pending:
            raise RuntimeError(
                "Resolve the pending release before starting another one"
            )


class Release:
    def __init__(self, db: Databases, host: Hosting):
        self.db, self.host, self.journal = db, host, Journal(db)

    def _source(self, live: dict) -> tuple[str, dict]:
        settings = self.host.settings(live)
        url = settings["DATABASE_URL"]
        if for_database(self.db.writer, database_name(url)) != url:
            raise RuntimeError(
                "Serving DB endpoint/principal does not match approved writer binding"
            )
        self.db.preflight(database_name(url))
        return database_name(url), settings

    def _archive(
        self, source: str, label: str, phase: str, directory: str
    ) -> tuple[Path, dict]:
        path = Path(directory) / "source.dump"
        self.db.snapshot(source, path)
        return path, self.host.backup(path, label, phase)

    def stage(self, label: str, revision: str, image: str, bundle: Path) -> None:
        """Bind and certify a new private clone of the currently serving database."""
        self.journal.exclusive(label)
        live, idle = self.host.slots()
        source, settings = self._source(live)
        self.host.prove_source(
            live, settings["DATABASE_URL"], settings["MIMIR_GIT_REVISION"]
        )
        stage, fresh = release_databases(label)
        self._validate_candidate(image, bundle, stage, fresh)
        data = {
            "source": source,
            "stage": stage,
            "fresh": fresh,
            "revision": revision,
            "image": image,
            "live_id": live["EnvironmentId"],
            "idle_id": idle["EnvironmentId"],
            "old_version": live["VersionLabel"],
            "old_revision": settings.get("MIMIR_GIT_REVISION"),
            "old_mode": settings.get("MIMIR_RELEASE_MODE"),
        }
        self.wake_idle(live, idle, source)
        self.journal.save(label, "staging", data)
        try:
            self._attach_stage(label, data, idle, settings, bundle)
            self._qualify_stage(data, idle)
        except Exception:
            self.journal.save(label, "stage-failed", data)
            raise
        self.journal.save(label, "staged", data)
        if output := os.getenv("GITHUB_OUTPUT"):
            with open(output, "a", encoding="utf-8") as stream:
                stream.write(
                    f"IDLE_ENV={idle['EnvironmentName']}\nIDLE_URL=http://{idle['CNAME']}\n"
                )

    def wake_idle(self, live: dict, idle: dict, source: str) -> None:
        """Prove the previous app can only boot privately or on a closed retained DB."""
        cfg = self.host.settings(idle)
        dbname = database_name(cfg["DATABASE_URL"])
        mode = cfg.get("MIMIR_RELEASE_MODE")
        if dbname == source:
            raise RuntimeError("Idle shares the serving database")
        if mode == "live":
            self._verify_retired_source(idle, dbname)
            self.host.power(live, idle, "start")
            return
        approved = {"staging": self.db.stage, "verify": self.db.reader}.get(mode)
        if not approved or cfg["DATABASE_URL"] != for_database(approved, dbname):
            raise RuntimeError("Unexpected private slot mode or database principal")
        self.host.power(live, idle, "start")
        self.host.probe(
            "http://" + idle["CNAME"], cfg["MIMIR_GIT_REVISION"], dbname, mode
        )
        self._verify_denial("http://" + idle["CNAME"])

    def _verify_retired_source(self, idle: dict, dbname: str) -> None:
        closed = self.db.conn.execute(
            "SELECT NOT datallowconn FROM pg_database WHERE datname=%s", (dbname,)
        ).fetchone()
        recorded = self.db.conn.execute(
            """SELECT EXISTS(SELECT FROM public.mimir_release_journal
            WHERE phase='released' AND evidence->>'source'=%s AND evidence->>'live_id'=%s
            AND evidence->>'old_version'=%s AND evidence->>'old_mode'='live')""",
            (dbname, idle["EnvironmentId"], idle["VersionLabel"]),
        ).fetchone()
        if closed != (True,) or recorded != (True,):
            raise RuntimeError(
                "Unqualified former serving environment; use parking bootstrap"
            )

    def _validate_candidate(
        self, image: str, bundle: Path, stage: str, fresh: str
    ) -> None:
        import yaml

        with ZipFile(bundle) as archive:
            manifest = yaml.safe_load(archive.read("docker-compose.yml"))
        if manifest["services"]["web"]["image"] != image or "@sha256:" not in image:
            raise ValueError("Bundle must reference this exact candidate image digest")
        if self.db.exists(stage) or self.db.exists(fresh):
            raise RuntimeError(
                "Candidate identity already exists; inspect journal before retry"
            )

    def _attach_stage(
        self, label: str, data: dict, idle: dict, settings: dict, bundle: Path
    ) -> None:
        with tempfile.TemporaryDirectory() as directory:
            archive, data["stage_backup"] = self._archive(
                data["source"], label, "stage", directory
            )
            self.db.staging_clone(data["stage"], archive)
        url = for_database(self.db.stage, data["stage"])
        key = secrets.token_hex(32)
        self.host.migrate(data["image"], url, secrets.token_hex(48))
        self.host.publish_bundle(label, bundle)
        self.host.bind(idle, label, data["revision"], url, "staging", key, settings)

    def _qualify_stage(self, data: dict, idle: dict) -> None:
        origin = "http://" + idle["CNAME"]
        self.host.probe(origin, data["revision"], data["stage"], "staging")
        self._verify_denial(origin)
        self.host.staged_journey(idle)

    @staticmethod
    def _verify_denial(origin: str) -> None:
        denial = requests.get(
            origin + "/auth/user/login/", timeout=8, allow_redirects=False
        )
        if denial.status_code != 503:
            raise RuntimeError("Clone accepted ordinary direct-origin traffic")

    def promote(
        self, label: str, window_seconds: int, reopen_reserve_seconds: int
    ) -> None:
        phase, data = self.journal.load(label)
        self.journal.exclusive(label)
        if phase != "staged" or not 0 < reopen_reserve_seconds < window_seconds:
            raise ValueError(
                "Require an approved, staged release with a measured reopening reserve inside the outage budget"
            )
        live, idle = self.host.slots()
        source, settings = self._source(live)
        self.host.prove_source(
            live, settings["DATABASE_URL"], settings["MIMIR_GIT_REVISION"]
        )
        self._verify_staged_binding(label, data, live, idle, source)
        self.host.probe(
            "http://" + idle["CNAME"], data["revision"], data["stage"], "staging"
        )
        with tempfile.TemporaryDirectory() as directory:
            _, data["recovery_point"] = self._archive(
                source, label, "promotion", directory
            )
        data["intake_pause"] = self.host.intake_receipt(label, source, "paused")
        data["reopen_reserve_seconds"] = reopen_reserve_seconds
        data["deadline"] = time.time() + window_seconds
        self.journal.save(label, "maintenance-intent", data)

        self._run_window(label, data, live, idle, source, settings, window_seconds)

    @staticmethod
    def _verify_staged_binding(
        label: str, data: dict, live: dict, idle: dict, source: str
    ) -> None:
        if (
            source,
            live["EnvironmentId"],
            idle["EnvironmentId"],
            live["VersionLabel"],
            idle["VersionLabel"],
        ) != (
            data["source"],
            data["live_id"],
            data["idle_id"],
            data["old_version"],
            label,
        ):
            raise RuntimeError(
                "Staging receipt no longer matches deployed slot identities"
            )

    def _run_window(
        self,
        label: str,
        data: dict,
        live: dict,
        idle: dict,
        source: str,
        settings: dict,
        window_seconds: int,
    ) -> None:
        def deadline_expired(*_args):
            raise TimeoutError("Approved maintenance window exhausted")

        previous = signal.signal(signal.SIGALRM, deadline_expired)
        signal.setitimer(signal.ITIMER_REAL, window_seconds)
        try:
            self._frozen_cutover(label, data, live, idle, source, settings)
            self.finish(label)
        except Exception:
            signal.setitimer(signal.ITIMER_REAL, 0)
            phase, _ = self.journal.load(label)
            if phase == "writes-may-be-open":
                self.host.maintenance(True)
            elif phase != "released":
                self.abort(label)
            raise
        finally:
            signal.setitimer(signal.ITIMER_REAL, 0)
            signal.signal(signal.SIGALRM, previous)

    def _frozen_cutover(
        self,
        label: str,
        data: dict,
        live: dict,
        idle: dict,
        source: str,
        settings: dict,
    ) -> None:
        self.host.maintenance(True)
        self._budget(data)
        self.journal.save(label, "fence-intent", data)
        data["marker"] = self.db.fence(source, min(60, self._budget(data)))
        self.journal.save(label, "frozen", data)
        self.db.fresh_copy(source, data["fresh"], data["marker"])
        url = for_database(self.db.writer, data["fresh"])
        key = secrets.token_hex(32)
        self._budget(data)
        self.host.migrate(data["image"], url, key)
        self.db.arm_readonly(data["fresh"])
        with psycopg.connect(for_database(self.db.reader, data["fresh"])) as check:
            if invariants(check) != data["marker"]:
                raise RuntimeError("Migration changed protected business invariants")
        self.host.bind(
            idle,
            label,
            data["revision"],
            for_database(self.db.reader, data["fresh"]),
            "verify",
            key,
            settings,
        )
        self.host.probe(
            "http://" + idle["CNAME"], data["revision"], data["fresh"], "verify"
        )
        self._budget(data)
        self.journal.save(label, "switch-intent", data)
        self.host.swap(live, idle)
        self.host.probe("https://" + HOST, data["revision"], data["fresh"], "verify")
        if self._budget(data) < data["reopen_reserve_seconds"]:
            raise TimeoutError(
                "Insufficient approved time left for verified write reopening"
            )
        self.journal.save(label, "writes-may-be-open", data)

    @staticmethod
    def _budget(data: dict) -> float:
        remaining = data["deadline"] - time.time()
        if remaining <= 0:
            raise RuntimeError("Approved maintenance window exhausted")
        return remaining

    def finish(self, label: str) -> None:
        """Recover forward after durable write intent; never discard newly accepted writes."""
        phase, data = self.journal.load(label)
        if phase != "writes-may-be-open":
            raise RuntimeError("Cannot reopen writes from this state")
        new, old, settings = self._verify_recovery_target(label, data)
        self.host.bind(
            new,
            label,
            data["revision"],
            for_database(self.db.writer, data["fresh"]),
            "live",
            "",
            settings,
        )
        self.host.probe("https://" + HOST, data["revision"], data["fresh"], "live")
        self._reopen(data["revision"])
        self.journal.save(label, "released", data)
        self.host.power(new, old, "stop")

    def _verify_recovery_target(
        self, label: str, data: dict
    ) -> tuple[dict, dict, dict]:
        new, old = self.host.slots()
        if (new["EnvironmentId"], old["EnvironmentId"], new["VersionLabel"]) != (
            data["idle_id"],
            data["live_id"],
            label,
        ):
            raise RuntimeError("Reconciliation required for ambiguous routing")
        if self.db.conn.execute(
            "SELECT datallowconn FROM pg_database WHERE datname=%s", (data["source"],)
        ).fetchone() != (False,):
            raise RuntimeError("Old database fence missing")
        settings = self.host.settings(old)
        target = self.host.settings(new)
        expected = {"verify": self.db.reader, "live": self.db.writer}.get(
            target.get("MIMIR_RELEASE_MODE")
        )
        if (
            not expected
            or target["DATABASE_URL"] != for_database(expected, data["fresh"])
            or settings["DATABASE_URL"] != for_database(self.db.writer, data["source"])
        ):
            raise RuntimeError("Unexpected runtime binding at write reopening")
        return new, old, settings

    def reconcile(self, label: str) -> None:
        """Record human reconciliation of paused intake after recovery or release."""
        phase, data = self.journal.load(label)
        if phase not in {"released", "aborted"} or "intake_pause" not in data:
            raise ValueError("Release has no completed cutover awaiting resumption")
        target = data["fresh"] if phase == "released" else data["source"]
        data["intake_resumption"] = self.host.intake_receipt(label, target, "resumed")
        self.journal.save(label, phase, data)

    def abort(self, label: str) -> None:
        """Only reverse before write reopening. Observe actual roles before any swap."""
        self.journal.exclusive(label)
        phase, data = self.journal.load(label)
        if phase in {"writes-may-be-open", "released"}:
            raise RuntimeError(
                "New writes may exist; forward repair or tested reconciliation required"
            )
        if phase in {"staged", "staging", "stage-failed"}:
            self.journal.save(label, "aborted", data)
            return
        if phase not in {
            "maintenance-intent",
            "fence-intent",
            "frozen",
            "switch-intent",
            "aborting",
        }:
            raise RuntimeError("No active cutover to abort")
        self.journal.save(label, "aborting", data)
        self._restore_old(data)
        self._reopen(data["old_revision"])
        self.journal.save(label, "aborted", data)

    def _restore_old(self, data: dict) -> None:
        current, other = self.host.slots()
        if {current["EnvironmentId"], other["EnvironmentId"]} != {
            data["live_id"],
            data["idle_id"],
        }:
            raise RuntimeError("Unknown EB binding; manual recovery required")
        old = current if current["EnvironmentId"] == data["live_id"] else other
        source, _ = self._source(old)
        if source != data["source"] or old["VersionLabel"] != data["old_version"]:
            raise RuntimeError("Previous release no longer matches rollback identity")
        if current != old:
            self.host.swap(current, old)
        self.db.connection_gate(source, True)
        if data["old_mode"] == "live":
            self.host.probe("https://" + HOST, data["old_revision"], source, "live")
        else:
            # Initial migration from the legacy release: control-plane identity plus
            # direct source health, then verify the public revision after clearing.
            self.host.until(
                lambda: (
                    requests.get(
                        "http://" + self.host.slots()[0]["CNAME"] + "/health/",
                        timeout=6,
                    ).json()["revision"]
                    == data["old_revision"]
                ),
                "previous serving revision",
            )

    def _reopen(self, revision: str) -> None:
        """Verify public service on the intended release; restore the notice on failure."""
        try:
            self.host.maintenance(False)

            def healthy():
                response = requests.get("https://" + HOST + "/health/", timeout=6)
                payload = response.json()
                return (
                    response.status_code == 200
                    and payload.get("status") == "healthy"
                    and payload.get("revision") == revision
                )

            self.host.until(healthy, "reopened public revision and database health")
        except Exception:
            self.host.maintenance(True)
            raise
