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


def test_candidate_with_selected_git_blob_returns_a_source_bound_edit(
    tmp_path, monkeypatch
):
    import subprocess
    from unittest.mock import Mock
    from scripts.operations import bug_investigation as worker

    source = tmp_path / "methodology/demo.py"
    source.parent.mkdir()
    source.write_text("def label():\n    return 'first'\n")
    for args in (
        ["init", "-q", "-b", "main"],
        ["add", "."],
        [
            "-c",
            "user.name=Test",
            "-c",
            "user.email=test@example.invalid",
            "commit",
            "-qm",
            "base",
        ],
        ["remote", "add", "origin", str(tmp_path)],
    ):
        subprocess.run(["git", *args], cwd=tmp_path, check=True)
    monkeypatch.chdir(tmp_path)
    path = "methodology/demo.py"
    replies = iter(
        [{"files": [path]}, dict(path=path, before="'first'", after="'second'")]
    )
    monkeypatch.setattr(worker, "ask", lambda *args: next(replies))
    result = worker.candidate(Mock(), {"title": "Wrong label"})
    assert result["state"] == "candidate-awaiting-verification"
    assert (
        result["source_revision"]
        == subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
    )
