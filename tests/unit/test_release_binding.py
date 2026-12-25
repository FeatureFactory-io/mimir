"""The served revision must agree with the deployed EB version label."""

import pytest

from scripts.operations.production_watch import release_matches

CUTOVER_LABEL = "v-mimir-cutover-7bec9e93-7bec9e9-r353"


@pytest.mark.parametrize(
    "label,revision",
    [
        ("v-v0.0.90-1bc32ef-r340", "v0.0.90"),
        ("qual-ci-12", "qual-ci-12"),
        (CUTOVER_LABEL, "v0.0.91"),
    ],
)
def test_release_matches_with_qualified_binding_returns_true(label, revision):
    assert release_matches(label, revision)


@pytest.mark.parametrize(
    "label,revision",
    [
        ("v-v0.0.90-1bc32ef-r340", "v0.0.91"),
        (CUTOVER_LABEL, "v0.0.92"),
        ("v-mimir-cutover-7bec9e93-7bec9e9-r354", "v0.0.91"),
        ("v-v0.0.90-1bc32ef-r340", ""),
        ("v-v0.0.90-1bc32ef-r340", None),
    ],
)
def test_release_matches_with_different_release_returns_false(label, revision):
    assert not release_matches(label, revision)
