"""Contract checks for Heimdall's deployable cloud worker."""

from pathlib import Path


def test_worker_with_fresh_home_uses_bedrock_workload_identity() -> None:
    """Prevent regression to the retired Mac identity and personal Codex session."""
    template = Path("infra/operations/heimdall-worker.yaml").read_text()
    assert 'model_provider="amazon-bedrock-runtime"' in template
    assert "aws sts get-caller-identity" in template
    assert "codex exec" in template
    assert "CODEX_HOME" in template
    assert "OPENAI_API_KEY" not in template


def test_worker_with_github_grant_verifies_repository_and_actor() -> None:
    """Require repository access under the intended App before the model starts."""
    template = Path("infra/operations/heimdall-worker.yaml").read_text()
    assert "featurefactory-mimir-heimdall[bot]" in template
    assert "1067951860" in template
    assert "gh auth git-credential" in template
