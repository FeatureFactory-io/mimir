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
