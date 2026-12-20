import pytest

from scripts.operations.bpe09_receiver import validate_edit


def test_validate_edit_with_tests_only_phase_rejects_application_edit():
    with pytest.raises(ValueError):
        validate_edit(
            "methodology/utils/fmt.py",
            "a",
            "b",
            {"methodology/utils/fmt.py": "a"},
            tests_only=True,
        )


def test_validate_edit_with_single_test_context_returns_new_text():
    assert (
        validate_edit(
            "tests/unit/test_fmt.py",
            "old",
            "new",
            {"tests/unit/test_fmt.py": "old"},
            tests_only=True,
        )
        == "new"
    )


def test_validate_edit_with_duplicate_context_fails_closed():
    with pytest.raises(ValueError):
        validate_edit(
            "tests/unit/test_fmt.py",
            "x",
            "y",
            {"tests/unit/test_fmt.py": "xx"},
            tests_only=True,
        )
