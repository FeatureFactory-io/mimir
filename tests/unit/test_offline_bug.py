import pytest
from scripts.operations.offline_bug import qualifies


def test_qualifies_with_missing_negative_control_refuses() -> None:
    result = {
        "case": "issue-episode:7:opened",
        "state": "merged-and-tested",
        "red": {"mismatched": []},
    }
    with pytest.raises(ValueError):
        qualifies(result, 7, "version")
