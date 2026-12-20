import sqlite3
from pathlib import Path

import pytest

from scripts.operations.pos.cloud_collector import sample_window


def test_sample_window_with_duplicate_tick_preserves_original_history(tmp_path):
    path = tmp_path / "history.sqlite"
    calls = []
    def sample(session, db, end):
        calls.append(end)
        db.execute("insert into samples values ('root', ?, 1)", (end,))
    assert sample_window(path, 900, None, sample)
    assert not sample_window(path, 900, None, sample)
    assert not sample_window(path, 600, None, sample)
    assert sample_window(path, 1200, None, sample)
    assert calls == [900, 1200]
    with sqlite3.connect(path) as db:
        assert db.execute("select count(*) from samples").fetchone() == (2,)


def test_sample_window_with_failed_collection_retries_same_window(tmp_path):
    def fail(*args):
        raise RuntimeError("collection failed")
    with pytest.raises(RuntimeError):
        sample_window(tmp_path / "db", 900, None, fail)
    assert sample_window(tmp_path / "db", 900, None, lambda *args: None)
