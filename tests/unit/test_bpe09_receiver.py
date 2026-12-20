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


def test_red_confirmed_with_unrelated_ui_failure_rejects_it():
    from xml.etree.ElementTree import fromstring
    from scripts.operations.bpe09_receiver import red_confirmed

    assert not red_confirmed(
        1, [fromstring("<testcase><failure>clipboard toast</failure></testcase>")]
    )
    assert red_confirmed(
        1,
        [
            fromstring(
                "<testcase><failure>AssertionError: BPE09_REGRESSION: missing output ID</failure></testcase>"
            )
        ],
    )


def test_select_reads_with_excess_requests_keeps_valid_unique_inventory_paths():
    from scripts.operations.bpe09_sources import select_reads

    paths = [f"factory/module{i}.py" for i in range(32)]
    requests = [{"path": "../private"}, *({"path": path} for path in paths), {"path": paths[0]}]
    selected = select_reads(requests, paths)
    assert list(selected) == paths[:16]
    assert selected[paths[0]] == []
