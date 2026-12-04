"""Integration tests for landing page hero primary CTA (FOB-LANDING-CTA)."""

import re

import pytest
from django.contrib.auth import get_user_model

User = get_user_model()


def _extract_testid_block(html: str, testid: str) -> str:
    pattern = rf'<a[^>]*data-testid="{re.escape(testid)}"[^>]*>.*?</a>'
    match = re.search(pattern, html, flags=re.DOTALL)
    assert match, f'Expected element with data-testid="{testid}"'
    return match.group(0)


@pytest.mark.django_db
class TestLandingHeroCta:
    def test_guest_landing_shows_register_with_user_plus_icon(self, client):
        response = client.get("/")

        assert response.status_code == 200
        body = response.content.decode()
        register_cta = _extract_testid_block(body, "landing-cta-register")
        assert "fa-user-plus" in register_cta
        assert "btn-success" in register_cta
        assert 'data-testid="landing-cta-connect-mcp"' not in body
        assert 'data-testid="landing-cta-connect"' not in body

    def test_authenticated_landing_shows_connect_mcp_primary_button(self, client):
        user = User.objects.create_user(username="maria", password="pass")
        client.force_login(user)
        response = client.get("/")

        assert response.status_code == 200
        body = response.content.decode()
        connect_cta = _extract_testid_block(body, "landing-cta-connect-mcp")
        assert "fa-plug" in connect_cta
        assert "btn-primary" in connect_cta
        assert 'data-testid="landing-cta-register"' not in body
        assert 'data-testid="landing-cta-connect"' not in body

    def test_connect_mcp_button_links_to_mcp_section(self, client):
        user = User.objects.create_user(username="maria2", password="pass")
        client.force_login(user)
        response = client.get("/")

        body = response.content.decode()
        connect_cta = _extract_testid_block(body, "landing-cta-connect-mcp")
        assert 'href="#mcp-config"' in connect_cta
        assert 'data-testid="landing-mcp-connect"' in body
        assert 'id="mcp-config"' in body

    def test_landing_mcp_section_replaces_windsurf_with_devin(self, client):
        """LANDING-CTA-03: Devin is the default MCP tab; Windsurf is gone."""
        response = client.get("/")

        assert response.status_code == 200
        body = response.content.decode()
        assert 'data-testid="tab-devin"' in body
        assert 'class="nav-link active" id="tab-devin"' in body
        assert 'class="tab-pane fade show active" id="pane-devin"' in body
        assert 'data-testid="pane-devin"' in body
        assert "~/.config/devin/mcp_config.json" in body
        assert "images/devin.svg" in body
        assert "tab-windsurf" not in body
        assert "pane-windsurf" not in body
        assert "images/windsurf.svg" not in body
        assert "~/.codeium/windsurf" not in body
        assert "Windsurf" not in body

    def test_landing_mcp_section_lists_grok_build_and_codex(self, client):
        """Grok Build replaces the Cursor MCP tab; Codex is a separate client."""
        response = client.get("/")

        assert response.status_code == 200
        body = response.content.decode()
        assert 'data-testid="tab-grok"' in body
        assert 'data-testid="pane-grok"' in body
        assert "Grok Build" in body
        assert "images/grok.svg" in body
        assert "~/.grok/config.toml" in body
        assert 'data-testid="tab-codex"' in body
        assert 'data-testid="pane-codex"' in body
        assert "images/openai.svg" in body
        assert "~/.codex/config.toml" in body
        assert "[mcp_servers.mimir]" in body
        assert "startup_timeout_sec = 60" in body
        assert "tab-cursor" not in body
        assert "pane-cursor" not in body
        assert "images/cursor.svg" not in body
