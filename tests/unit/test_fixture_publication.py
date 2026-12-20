"""Fixture-maintenance publication stays separate from ordinary BPE-09."""

import pytest

from scripts.operations.bpe09_publication import inspect_patch
from scripts.operations.fixture_publication import inspect_fixture_patch

RANKING_PATCH = b"""diff --git a/test-data/experts/cedar-rfp-01.json b/test-data/experts/cedar-rfp-01.json
--- a/test-data/experts/cedar-rfp-01.json
+++ b/test-data/experts/cedar-rfp-01.json
@@ -680,4 +680,6 @@
   "expected_development_order": [
+    "sreed",
     "mchen",
+    "mrodriguez",
     "jlee"
   ],
diff --git a/tests/e2e/test_expert_cards.py b/tests/e2e/test_expert_cards.py
--- a/tests/e2e/test_expert_cards.py
+++ b/tests/e2e/test_expert_cards.py
@@ -54,6 +54,7 @@
     email: str
+    primary_category: str
"""


def test_bpe09_inspect_patch_with_ranking_fixture_still_rejects() -> None:
    with pytest.raises(ValueError, match="unqualified publication target"):
        inspect_patch(RANKING_PATCH)


def test_inspect_fixture_patch_with_reviewed_ranking_change_accepts() -> None:
    paths = inspect_fixture_patch(RANKING_PATCH)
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
