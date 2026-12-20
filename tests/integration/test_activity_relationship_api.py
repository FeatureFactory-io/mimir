"""API regression for activity relationship IDs returned to the MCP facade."""

import pytest
from django.contrib.auth import get_user_model
from rest_framework.test import APIClient

from methodology.models import Activity, Artifact, ArtifactInput, Playbook, Workflow

User = get_user_model()


@pytest.mark.django_db
def test_mcp_activity_detail_includes_saved_relationship_ids() -> None:
    user = User.objects.create_user(username="rel_user", password="pass")
    playbook = Playbook.objects.create(
        name="Rel Playbook",
        description="",
        category="development",
        status="draft",
        author=user,
    )
    workflow = Workflow.objects.create(
        playbook=playbook, name="Ops", abbreviation="OPS", order=1
    )
    producer = Activity.objects.create(
        workflow=workflow, name="Investigate", guidance="Look.", order=1
    )
    activity = Activity.objects.create(
        workflow=workflow,
        name="Respond",
        guidance="Act.",
        order=2,
        predecessor=producer,
    )
    Artifact.objects.create(
        name="Earlier Record",
        type="Document",
        produced_by=producer,
        playbook=playbook,
    )
    artifact = Artifact.objects.create(
        name="Incident Investigation Record",
        type="Document",
        produced_by=producer,
        playbook=playbook,
    )
    binding = ArtifactInput.objects.create(
        artifact=artifact, activity=activity, is_required=True
    )
    client = APIClient()
    client.force_authenticate(user)
    response = client.get(f"/api/activities/{activity.pk}/")
    assert response.status_code == 200
    payload = response.json()
    assert payload["input_artifacts"][0]["id"] == artifact.pk
    assert payload["input_artifacts"][0]["id"] != binding.pk
    assert payload["input_artifacts"][0]["is_required"] is True
    assert payload["predecessor_id"] == producer.pk
