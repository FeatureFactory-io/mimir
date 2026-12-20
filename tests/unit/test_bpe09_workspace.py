import pytest

from scripts.operations.bpe09_workspace import export_paths


def test_export_paths_with_frozen_test_refuses_candidate():
    with pytest.raises(ValueError):
        export_paths(["tests/unit/test_example.py"], {"tests/unit/test_example.py"})


def test_export_paths_with_tracked_ordinary_source_accepts_candidate():
    assert export_paths(["methodology/views.py"], {"methodology/views.py"}) == ["methodology/views.py"]


def test_export_paths_with_control_files_refuses_candidate():
    with pytest.raises(ValueError):
        export_paths([".github/workflows/publish.yml"], {".github/workflows/publish.yml"})
