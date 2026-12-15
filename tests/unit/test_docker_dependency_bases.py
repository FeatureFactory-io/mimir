"""Dependency images must stop before copying any application source."""

from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.parametrize(("recipe", "requirements"), [
    ("Dockerfile", "requirements.txt"),
    ("Dockerfile.mcp", "requirements-facade.txt"),
])
def test_dependency_stage_with_each_recipe_contains_only_dependency_inputs(
    recipe: str, requirements: str
) -> None:
    """Only the matching requirements file may be copied into the retained base."""
    base, application = (ROOT / recipe).read_text().split("FROM ${DEPENDENCY_BASE}\n")
    assert "AS local-dependencies" in base
    assert [line for line in base.splitlines() if line.startswith("COPY ")] == [
        f"COPY {requirements} ."
    ]
    assert "pip install" in base and "apt-get install" in base
    assert "pip install" not in application and "apt-get install" not in application
