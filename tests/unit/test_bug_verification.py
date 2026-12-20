import pytest
from scripts.operations.bug_verification import checked_edit


def test_checked_edit_with_changed_source_rejects_candidate() -> None:
    with pytest.raises(ValueError):
        checked_edit(
            "a = 1\n", {"base": "bad", "proposal": {"before": "1", "after": "2"}}
        )


def test_checked_edit_with_different_function_or_module_rejects_candidate() -> None:
    from hashlib import sha256

    text = "def render(text):\n    return text\n"
    with pytest.raises(ValueError):
        checked_edit(
            text,
            dict(
                base=sha256(text.encode()).hexdigest(),
                proposal=dict(before="return text", after="return text\n\nextra = 1"),
            ),
        )


def test_checked_edit_with_ordinary_body_edit_preserves_public_contract() -> None:
    from hashlib import sha256
    source="def render(text):\n    return text\n"
    candidate=dict(base=sha256(source.encode()).hexdigest(),proposal=dict(before="return text",after="return text.strip()"))
    assert checked_edit(source,candidate,function="render").endswith("return text.strip()\n")
