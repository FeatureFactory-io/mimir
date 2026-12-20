import pytest
from scripts.operations.bug_investigation import normalized_edit


def test_normalized_edit_with_structured_regression_retains_source_bound_edit():
    proposal = dict(
        path="example.py",
        before="old",
        after="new",
        diagnosis="defect",
        regression=["example"],
    )
    assert normalized_edit(proposal, {"example.py": "old"})["regression"] == ["example"]


def test_normalized_edit_with_unselected_path_rejects():
    with pytest.raises(ValueError):
        normalized_edit(
            dict(path="other.py", before="old", after="new"), {"example.py": "old"}
        )
