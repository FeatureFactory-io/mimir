"""PostgreSQL operations for disposable staging clones and fenced promotion.

The controller connects to a separate control database. All persisted names are
validated independently from URLs; connection strings never enter the journal.
"""

from __future__ import annotations

import hashlib
import os
import re
import subprocess
import time
from pathlib import Path
from urllib.parse import unquote, urlsplit, urlunsplit

import psycopg
from psycopg import sql

RDS_TRUST_DIR = "/etc/pki/mimir-rds"
SAFE_NAME = re.compile(r"[a-z_][a-z0-9_]{0,62}\Z")
RELEASE_NAME = re.compile(r"[A-Za-z0-9_.-]{1,100}\Z")
BUSINESS_TABLES = {
    "auth_user": (
        "id",
        "username",
        "email",
        "password",
        "is_active",
        "is_staff",
        "is_superuser",
    ),
    "methodology_playbook": (
        "id",
        "name",
        "description",
        "author_id",
        "status",
        "version",
    ),
    "methodology_workflow": ("id", "name", "description", "playbook_id", "order"),
    "methodology_processimprovementproposal": ("id", "title", "playbook_id", "status"),
}


def database_name(url: str) -> str:
    """Return the validated logical database name from a PostgreSQL URI."""
    parsed = urlsplit(url)
    name = unquote(parsed.path.lstrip("/"))
    if (
        parsed.scheme not in {"postgresql", "postgres"}
        or not parsed.hostname
        or not SAFE_NAME.fullmatch(name)
    ):
        raise ValueError("Expected an explicit PostgreSQL database URI")
    return name


def for_database(url: str, name: str) -> str:
    """Preserve credentials and TLS parameters while selecting a logical DB."""
    if not SAFE_NAME.fullmatch(name):
        raise ValueError("Unsafe database name")
    return urlunsplit(urlsplit(url)._replace(path="/" + name))


def release_databases(label: str) -> tuple[str, str]:
    """Generate stable, non-reusable names per immutable release label."""
    if not RELEASE_NAME.fullmatch(label):
        raise ValueError("Invalid release label")
    suffix = hashlib.sha256(label.encode()).hexdigest()[:20]
    return "mimir_stage_" + suffix, "mimir_live_" + suffix


def role(url: str) -> str:
    name = unquote(urlsplit(url).username or "")
    if not SAFE_NAME.fullmatch(name):
        raise ValueError("Expected a named database principal")
    return name


def client_env(url: str) -> dict[str, str]:
    """Use libpq environment variables; never put credentials in process arguments."""
    from psycopg.conninfo import conninfo_to_dict

    params = conninfo_to_dict(url)
    result = {k: v for k, v in os.environ.items() if not k.startswith("PG")}
    mapping = {
        "dbname": "PGDATABASE",
        "user": "PGUSER",
        "host": "PGHOST",
        "hostaddr": "PGHOSTADDR",
        "port": "PGPORT",
        "password": "PGPASSWORD",
        "sslmode": "PGSSLMODE",
        "sslrootcert": "PGSSLROOTCERT",
        "application_name": "PGAPPNAME",
    }
    for key, value in params.items():
        if key not in mapping:
            raise ValueError("Unsupported connection option: " + key)
        result[mapping[key]] = value
    return result


def invariants(conn: psycopg.Connection) -> dict[str, dict]:
    """Stream deterministic binary business projections; journal only counts and digests."""
    observed = {}
    for table, columns in BUSINESS_TABLES.items():
        query = sql.SQL(
            "COPY (SELECT {} FROM {} ORDER BY id) TO STDOUT (FORMAT BINARY)"
        ).format(sql.SQL(",").join(map(sql.Identifier, columns)), sql.Identifier(table))
        digest = hashlib.sha256()
        with conn.cursor() as cursor:
            with cursor.copy(query) as rows:
                for block in rows:
                    digest.update(block)
            observed[table] = {"rows": cursor.rowcount, "sha256": digest.hexdigest()}
    return observed


class Databases:
    """One advisory-lock holding control session; server fences survive disconnect."""

    def __init__(self, control: str, writer: str, stage: str, reader: str):
        self.control, self.writer, self.stage, self.reader = (
            control,
            writer,
            stage,
            reader,
        )
        targets = [
            (urlsplit(u).hostname, urlsplit(u).port or 5432)
            for u in (control, writer, stage, reader)
        ]
        if (
            len(set(targets)) != 1
            or len({role(u) for u in (control, writer, stage, reader)}) != 4
        ):
            raise ValueError("Require one cluster and four distinct principals")
        if targets[0][0] not in {"localhost", "127.0.0.1", "::1"}:
            for uri in (control, writer, stage, reader):
                options = client_env(uri)
                if (
                    options.get("PGSSLMODE") != "verify-full"
                    or options.get("PGSSLROOTCERT") != RDS_TRUST_DIR + "/ca.pem"
                ):
                    raise ValueError(
                        "Require hostname-validated TLS and the provisioned RDS trust bundle"
                    )
        self.conn = psycopg.connect(control, autocommit=True, connect_timeout=10)
        if not self.conn.execute(
            "SELECT pg_try_advisory_lock(hashtext('mimir:all-release-routes'))"
        ).fetchone()[0]:
            self.conn.close()
            raise RuntimeError("Another Mimir release operation owns the lock")

    def preflight(self, source: str) -> None:
        """Require an isolated application-specific source and low-privilege test roles."""
        if source != "mimir" and not re.fullmatch("mimir_live_[a-f0-9]{20}", source):
            raise ValueError("Serving DB is outside the Mimir release namespace")
        with self.conn.cursor() as cur:
            cur.execute(
                """SELECT r.rolsuper OR r.rolcreaterole OR r.rolreplication OR r.rolbypassrls,
                r.rolcreatedb,pg_has_role(current_user,d.datdba,'USAGE'),
                pg_has_role(current_user,%s,'USAGE'),pg_has_role(current_user,%s,'USAGE')
                FROM pg_roles r JOIN pg_database d ON d.datname=%s WHERE r.rolname=current_user""",
                (role(self.writer), role(self.stage), source),
            )
            if cur.fetchone() != (False, True, True, True, True):
                raise RuntimeError(
                    "Controller requires scoped DB ownership and CREATEDB, without cluster administration"
                )
        allowed = {role(self.writer), role(self.stage), "pg_signal_backend"}
        memberships = self.conn.execute("""SELECT parent.rolname FROM pg_auth_members m
            JOIN pg_roles child ON child.oid=m.member JOIN pg_roles parent ON parent.oid=m.roleid
            WHERE child.rolname=current_user""").fetchall()
        if set(row[0] for row in memberships) - allowed:
            raise RuntimeError("Controller has unexpected cluster role memberships")
        for url in (self.writer, self.stage, self.reader):
            principal = role(url)
            row = self.conn.execute(
                """
                SELECT rolsuper OR rolcreatedb OR rolcreaterole OR rolreplication OR rolbypassrls
                       OR EXISTS(SELECT FROM pg_auth_members WHERE member=r.oid),
                       has_database_privilege(rolname,%s,'CONNECT')
                FROM pg_roles r WHERE rolname=%s
            """,
                (source, principal),
            ).fetchone()
            if url == self.writer:
                if row != (False, True):
                    raise RuntimeError(
                        "Serving writer must have CONNECT and no privileged role"
                    )
                continue
            if row != (False, False) and not (
                url == self.reader and row == (False, True)
            ):
                raise RuntimeError(
                    "Staging and probe principals must be isolated and unprivileged"
                )

    def exists(self, name: str) -> bool:
        return bool(
            self.conn.execute(
                "SELECT FROM pg_database WHERE datname=%s", (name,)
            ).fetchall()
        )

    def connection_gate(self, name: str, enable: bool) -> None:
        """Close or reopen the database at server level, including direct clients."""
        self.conn.execute(
            sql.SQL("ALTER DATABASE {} ALLOW_CONNECTIONS {}").format(
                sql.Identifier(name), sql.Literal(enable)
            )
        )

    def fence(self, source: str, drain_seconds: float) -> dict[str, dict]:
        """Drain transactions then evict idle sessions and verify a denied reconnect."""
        self.preflight(source)
        admin_url = for_database(self.control, source)
        with psycopg.connect(admin_url, autocommit=True) as observer:
            pid = observer.info.backend_pid
            self.connection_gate(source, False)
            end = time.monotonic() + drain_seconds
            while True:
                self.conn.execute(
                    """SELECT pg_terminate_backend(pid)
                    FROM pg_stat_activity WHERE datname=%s AND pid<>%s AND state='idle'""",
                    (source, pid),
                )
                left = self.conn.execute(
                    "SELECT count(*) FROM pg_stat_activity WHERE datname=%s AND pid<>%s",
                    (source, pid),
                ).fetchone()[0]
                if not left:
                    break
                if time.monotonic() >= end:
                    raise RuntimeError("Writer drain deadline exceeded")
                time.sleep(0.2)
            if self.conn.execute(
                "SELECT count(*) FROM pg_prepared_xacts WHERE database=%s", (source,)
            ).fetchone()[0]:
                raise RuntimeError("Outstanding prepared transaction")
            if observer.execute("""SELECT EXISTS(SELECT FROM methodology_processimprovementproposal
                    WHERE status IN ('submitted','processing_galdr'))""").fetchone()[0]:
                raise RuntimeError("Unfinished Galdr work remains at write fence")
            if observer.execute("""SELECT EXISTS(SELECT subname FROM pg_subscription WHERE subdbid=
                 (SELECT oid FROM pg_database WHERE datname=current_database())) OR
                 EXISTS(SELECT FROM pg_replication_slots WHERE database=current_database())""").fetchone()[
                0
            ]:
                raise RuntimeError("Unqualified logical replication on source database")
            marker = invariants(observer)
        try:
            with psycopg.connect(for_database(self.writer, source), connect_timeout=3):
                pass
        except psycopg.OperationalError as exc:
            # libpq may omit SQLSTATE for a connection rejected during startup.
            if "not currently accepting connections" not in str(exc):
                raise RuntimeError(
                    "Unexpected failure proving database fence"
                ) from None
        else:
            raise RuntimeError("Database still accepts the writer")
        return marker

    def restrict(self, name: str, *principals: str) -> None:
        """Limit database access to explicitly named service roles."""
        db = sql.Identifier(name)
        self.conn.execute(sql.SQL("REVOKE ALL ON DATABASE {} FROM PUBLIC").format(db))
        for principal in principals:
            self.conn.execute(
                sql.SQL("GRANT CONNECT ON DATABASE {} TO {}").format(
                    db, sql.Identifier(principal)
                )
            )

    def snapshot(self, source: str, path: Path) -> None:
        """Create a consistent custom archive with a compatible PostgreSQL client."""
        if path.exists():
            raise FileExistsError("Refusing to overwrite independent backup")
        major = self.conn.info.server_version // 10000
        for binary in ("pg_dump", "pg_restore"):
            version = subprocess.check_output([binary, "--version"], text=True)
            match = re.search(r"PostgreSQL\) (\d+)", version)
            if not match or int(match[1]) != major:
                raise RuntimeError(
                    "Install dump and restore clients matching the server major version"
                )
        subprocess.run(
            [
                "pg_dump",
                "--format=custom",
                "--no-owner",
                "--no-acl",
                "--file",
                str(path),
            ],
            env=client_env(for_database(self.control, source)),
            check=True,
        )

    def staging_clone(self, target: str, archive: Path) -> None:
        """Restore live data into an empty stage-only DB, then invalidate copied logins."""
        if not re.fullmatch("mimir_stage_[a-f0-9]{20}", target):
            raise ValueError("Invalid staging database")
        self.conn.execute(
            sql.SQL(
                "CREATE DATABASE {} OWNER {} TEMPLATE template0 ALLOW_CONNECTIONS false"
            ).format(sql.Identifier(target), sql.Identifier(role(self.stage)))
        )
        self.restrict(target, role(self.stage), role(self.control))
        self.connection_gate(target, True)
        url = for_database(self.stage, target)
        subprocess.run(
            [
                "pg_restore",
                "--exit-on-error",
                "--single-transaction",
                "--no-owner",
                "--no-acl",
                "--dbname",
                target,
                str(archive),
            ],
            env=client_env(url),
            check=True,
        )
        with psycopg.connect(url) as db:
            db.execute("TRUNCATE django_session, authtoken_token")
            db.execute("UPDATE auth_user SET password='!'")
            # Password reset / verification links must not cross deployment roles.
            db.execute("DELETE FROM accounts_useremailverification")

    def fresh_copy(self, source: str, target: str, expected: dict) -> None:
        """Physically clone the writer-fenced DB, preserving sequences and large objects."""
        if not re.fullmatch("mimir_live_[a-f0-9]{20}", target):
            raise ValueError("Invalid fresh database")
        state = self.conn.execute(
            "SELECT datallowconn FROM pg_database WHERE datname=%s", (source,)
        ).fetchone()
        if state != (False,):
            raise RuntimeError("Fresh copy requires an intact source write fence")
        self.conn.execute(
            sql.SQL(
                "CREATE DATABASE {} OWNER {} TEMPLATE {} ALLOW_CONNECTIONS false"
            ).format(
                sql.Identifier(target),
                sql.Identifier(role(self.control)),
                sql.Identifier(source),
            )
        )
        self.restrict(target, role(self.control), role(self.writer))
        self.connection_gate(target, True)
        with psycopg.connect(for_database(self.control, target)) as check:
            check.execute(
                sql.SQL("GRANT USAGE, CREATE ON SCHEMA public TO {}").format(
                    sql.Identifier(role(self.writer))
                )
            )
            if invariants(check) != expected:
                raise RuntimeError("Fresh copy business invariants mismatch")

    def arm_readonly(self, target: str) -> None:
        """Before attaching the app, grant the probe role read-only access."""
        self.restrict(target, role(self.reader))
        who = sql.Identifier(role(self.reader))
        with psycopg.connect(for_database(self.control, target)) as admin:
            admin.execute("REVOKE CREATE ON SCHEMA public FROM PUBLIC")
            admin.execute(sql.SQL("GRANT USAGE ON SCHEMA public TO {}").format(who))
            admin.execute(
                sql.SQL("GRANT SELECT ON ALL TABLES IN SCHEMA public TO {}").format(who)
            )
        with psycopg.connect(for_database(self.reader, target)) as db:
            if db.execute("""SELECT EXISTS(SELECT FROM pg_proc p JOIN pg_namespace n ON p.pronamespace=n.oid
                    WHERE n.nspname NOT IN ('information_schema','pg_catalog') AND p.prosecdef
                    AND has_function_privilege(current_user,p.oid,'EXECUTE')) OR
                 has_schema_privilege(current_user,'public','CREATE') OR
                 EXISTS(SELECT FROM pg_class WHERE relkind='S' AND relnamespace='public'::regnamespace
                    AND has_sequence_privilege(current_user,oid,'USAGE,UPDATE'))""").fetchone()[
                0
            ]:
                raise RuntimeError(
                    "Probe principal can cause effects through a routine, schema or sequence"
                )
            if db.execute("""SELECT EXISTS(SELECT FROM pg_class WHERE relnamespace='public'::regnamespace
                 AND relkind IN ('r','p') AND has_table_privilege(current_user, oid, 'INSERT,UPDATE,DELETE,TRUNCATE'))""").fetchone()[
                0
            ]:
                raise RuntimeError("Probe principal has unexpected DML")
            try:
                db.execute("UPDATE auth_user SET password=password WHERE false")
            except psycopg.errors.InsufficientPrivilege:
                db.rollback()
            else:
                raise RuntimeError("Probe principal passed a real write test")
