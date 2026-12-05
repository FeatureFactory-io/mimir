"""Experts directory API and MCP service contracts."""

from __future__ import annotations

import pytest
from django.urls import reverse
from fastmcp import Client
from rest_framework.authtoken.models import Token
from rest_framework.test import APIClient

from mcp_integration.context import set_current_user
from mcp_integration.tools import initialize_mcp
from methodology.services.expert_profile_preferences import save_privacy_preferences
from tests.support.experts_data import CedarDataset
from tests.support.karma_mcp import decode_tool_payload

pytestmark = pytest.mark.django_db


def _auth_client(cedar_dataset: CedarDataset) -> APIClient:
    elena = cedar_dataset.users_by_username["esvensson"]
    token, _ = Token.objects.get_or_create(user=elena)
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Token {token.key}")
    return client


def test_list_experts_design_includes_sixth_beyond_web_cap(
    cedar_dataset: CedarDataset,
) -> None:
    """API list returns every listed Design expert, not only five."""
    client = _auth_client(cedar_dataset)
    response = client.get(reverse("api-expert-list"), {"category": "design"})
    assert response.status_code == 200
    usernames = [row["username"] for row in response.data]
    assert "tmartin" in usernames
    assert len(usernames) >= 6


def test_mcp_get_expert_hides_email_when_sharing_off(
    cedar_dataset: CedarDataset,
) -> None:
    """get_expert omits email when share_email is off."""
    maria = cedar_dataset.users_by_username["mrodriguez"]
    save_privacy_preferences(
        maria,
        show_on_experts=True,
        share_email=False,
        request_id="cedar-mcp-email",
    )
    client = _auth_client(cedar_dataset)
    response = client.get(
        reverse("api-expert-detail", kwargs={"pk": maria.username})
    )
    assert response.status_code == 200
    assert "email" not in response.data
    assert response.data["recommend_mailto"].startswith("mailto:")


def test_unlisted_expert_absent_from_list_search_and_detail(
    cedar_dataset: CedarDataset,
) -> None:
    """Board-off expert is absent from list/search and 404 on detail."""
    maria = cedar_dataset.users_by_username["mrodriguez"]
    save_privacy_preferences(
        maria,
        show_on_experts=False,
        share_email=True,
        request_id="cedar-mcp-board",
    )
    client = _auth_client(cedar_dataset)
    listed = client.get(reverse("api-expert-list"), {"category": "design"})
    assert "mrodriguez" not in [row["username"] for row in listed.data]
    search = client.get(
        reverse("api-expert-search"),
        {"q": "accessibility", "category": "design"},
    )
    assert search.status_code == 200
    assert [row["username"] for row in search.data] == []
    detail = client.get(
        reverse("api-expert-detail", kwargs={"pk": maria.username})
    )
    assert detail.status_code == 404


@pytest.mark.django_db(transaction=True)
async def test_fastmcp_client_calls_each_registered_expert_tool(
    cedar_dataset: CedarDataset,
) -> None:
    """T1: a FastMCP client calls list_experts, search_experts, and get_expert."""
    set_current_user(cedar_dataset.users_by_username["esvensson"])
    async with Client(initialize_mcp()) as client:
        names = {tool.name for tool in await client.list_tools()}
        assert {"list_experts", "search_experts", "get_expert"} <= names
        listed = decode_tool_payload(
            await client.call_tool("list_experts", {"category": "design"})
        )
        found = decode_tool_payload(
            await client.call_tool(
                "search_experts", {"query": "keyboard", "category": "all"}
            )
        )
        profile = decode_tool_payload(
            await client.call_tool("get_expert", {"username": "mrodriguez"})
        )
    rows = listed if isinstance(listed, list) else listed.get("result", listed)
    matches = found if isinstance(found, list) else found.get("result", found)
    body = profile if isinstance(profile, dict) and "username" in profile else profile
    assert any(row["username"] == "mrodriguez" for row in rows)
    assert any(row["username"] == "mrodriguez" for row in matches)
    assert body["username"] == "mrodriguez"
    assert body["recommend_mailto"].startswith("mailto:?")