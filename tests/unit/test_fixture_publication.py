"""Fixture-maintenance publication stays separate from ordinary BPE-09."""

import subprocess

import pytest

from scripts.operations.bpe09_publication import inspect_patch
from scripts.operations.fixture_publication import inspect_fixture_patch


def _ranking_patch() -> bytes:
    return subprocess.check_output(
        [
            "git",
            "diff",
            "origin/main",
            "--",
            "test-data/experts/cedar-rfp-01.json",
            "tests/e2e/test_expert_cards.py",
        ]
    )


def test_bpe09_inspect_patch_with_ranking_fixture_still_rejects() -> None:
    with pytest.raises(ValueError, match="unqualified publication target"):
        inspect_patch(_ranking_patch())


def test_inspect_fixture_patch_with_reviewed_ranking_change_accepts() -> None:
    paths = inspect_fixture_patch(_ranking_patch())
    assert "test-data/experts/cedar-rfp-01.json" in paths
    assert "tests/e2e/test_expert_cards.py" in paths


def test_inspect_fixture_patch_with_product_code_rejects() -> None:
    patch = (
        b"diff --git a/methodology/utils/search_highlight.py "
        b"b/methodology/utils/search_highlight.py\n"
        b"--- a/methodology/utils/search_highlight.py\n"
        b"+++ b/methodology/utils/search_highlight.py\n"
        b"@@ -1 +1 @@\n-old\n+new\n"
    )
    with pytest.raises(ValueError, match="fixture-maintenance"):
        inspect_fixture_patch(patch)
