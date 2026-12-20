"""Run the production POS collector with cloud workload identity and versioned sample history."""
import logging
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import time
from typing import Any, Callable

import boto3

from .collect import WINDOW, collect

BUCKET = "mimir-heimdall-operations-411113550285-us-east-1"
KEY = "monitoring/production/pos-samples.sqlite3"
HISTORY_SECONDS = 86400
LOG = logging.getLogger(__name__)


def sample_window(path: Path, end: int, session: Any, sampler: Callable = collect) -> bool:
    """Collect one aligned measurement window, preserving samples and last completed window.

    :param path: Local transactional copy of the cloud history.
    :param end: UTC epoch at the end of the selected window.
    :param session: Cloud workload session used by the existing collector.
    :param sampler: Production collector or deterministic test implementation.
    :return: Whether a fresh window completed.
    :raises ValueError: If the clock is invalid.
    """
    if type(end) is not int or end <= 0 or end % WINDOW:
        raise ValueError("Expected an aligned positive POS timestamp")
    with sqlite3.connect(path) as db:
        db.execute("create table if not exists samples(key text, at integer, value real, primary key(key,at))")
        db.execute("create table if not exists collected(id integer primary key, at integer not null)")
        if db.execute("select 1 from collected where id=1 and at>=?", (end,)).fetchone():
            return False
        sampler(session, db, end)
        db.execute("delete from samples where at<?", (end-HISTORY_SECONDS,))
        db.execute("insert or replace into collected values (1,?)", (end,))
    return True


def handler(event: dict, context: Any) -> dict:
    """Restore original samples, publish the current observations and commit history by ETag.

    :param event: AWS schedule wake.
    :param context: Lambda context.
    :return: Receipt for the committed history or an already completed window.
    :raises ClientError: If durable history cannot be read or committed.
    """
    session = boto3.Session(region_name="us-east-1")
    s3 = session.client("s3")
    previous = s3.get_object(Bucket=BUCKET, Key=KEY)
    end = int(time.time()) // WINDOW * WINDOW
    with TemporaryDirectory() as directory:
        path = Path(directory) / "samples.sqlite"
        path.write_bytes(previous["Body"].read())
        if not sample_window(path, end, session):
            return {"window": end, "status": "already-collected"}
        result = s3.put_object(Bucket=BUCKET, Key=KEY, Body=path.read_bytes(), IfMatch=previous["ETag"])
    LOG.warning("Committed POS window %s as history version %s", end, result["VersionId"])
    return {"window": end, "history_version": result["VersionId"]}
