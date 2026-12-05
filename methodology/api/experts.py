"""Read-only Experts directory API for MCP HTTP facade parity."""

from __future__ import annotations

import logging
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from methodology.models import ExpertProfile
from methodology.services.expert_profile_preferences import read_privacy_preferences
from methodology.services.expert_recommend import build_expert_recommend_mailto
from methodology.services.experts_service import (
    LIST_CATEGORY_ALL,
    ExpertsService,
    _CORRELATION_ID,
)

logger = logging.getLogger(__name__)


class ExpertDirectoryViewSet(viewsets.ViewSet):
    """Token-authenticated read-only expert discovery endpoints."""

    permission_classes = [IsAuthenticated]

    def list(self, request) -> Response:
        """Return every listed expert in a category without the web five-person cap."""
        category = request.query_params.get("category", "development")
        correlation_id = _safe_correlation_id(request)
        logger.info(
            "list_experts | entry | category=%s actor_user_id=%s correlation_id=%s",
            category,
            request.user.pk,
            correlation_id,
        )
        try:
            projections = ExpertsService().list_listed_experts(
                category, correlation_id=correlation_id
            )
        except ValueError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        payload = [
            _serialize_projection_row(projection, summaries=_summaries_for(projections))
            for projection in projections
        ]
        logger.info(
            "list_experts | exit | returned_count=%s correlation_id=%s",
            len(payload),
            correlation_id,
        )
        return Response(payload)

    @action(detail=False, methods=["get"], url_path="search")
    def search(self, request) -> Response:
        """Search listed experts by public text fields."""
        query = request.query_params.get("q", "")
        category = request.query_params.get("category", LIST_CATEGORY_ALL)
        correlation_id = _safe_correlation_id(request)
        logger.info(
            "search_experts | entry | category=%s actor_user_id=%s correlation_id=%s",
            category,
            request.user.pk,
            correlation_id,
        )
        try:
            projections = ExpertsService().search_listed_experts(
                query, category=category, correlation_id=correlation_id
            )
        except ValueError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        payload = [
            _serialize_projection_row(projection, summaries=_summaries_for(projections))
            for projection in projections
        ]
        logger.info(
            "search_experts | exit | returned_count=%s correlation_id=%s",
            len(payload),
            correlation_id,
        )
        return Response(payload)

    def retrieve(self, request, pk: str | None = None) -> Response:
        """Return one public expert with optional email and recommend mailto."""
        username = pk or ""
        correlation_id = _safe_correlation_id(request)
        logger.info(
            "get_expert | entry | username=%s actor_user_id=%s correlation_id=%s",
            username,
            request.user.pk,
            correlation_id,
        )
        try:
            detail = ExpertsService.public_detail(username, correlation_id=correlation_id)
        except LookupError:
            logger.info(
                "get_expert | exit | status=not_found correlation_id=%s",
                correlation_id,
            )
            return Response({"detail": "Not found."}, status=status.HTTP_404_NOT_FOUND)
        except ValueError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        from django.urls import reverse

        profile_url = request.build_absolute_uri(
            reverse("expert_detail", kwargs={"username": detail["username"]})
        )
        payload = dict(detail)
        payload["recommend_mailto"] = build_expert_recommend_mailto(
            detail, profile_absolute_url=profile_url
        )
        _, share_email = read_privacy_preferences(detail["subject_id"])
        if share_email:
            email = (
                get_user_model()
                .objects.filter(pk=detail["subject_id"])
                .values_list("email", flat=True)
                .first()
            )
            if isinstance(email, str) and email.strip():
                try:
                    validate_email(email)
                except ValidationError:
                    pass
                else:
                    payload["email"] = email
        public_books = payload.pop("public_playbooks", ())
        payload["public_playbook_titles"] = tuple(book["title"] for book in public_books)
        logger.info(
            "get_expert | exit | status=ok correlation_id=%s",
            correlation_id,
        )
        return Response(_json_safe_detail(payload))


def _safe_correlation_id(request) -> str:
    """Return a bounded correlation id for service logging."""
    header = request.headers.get("X-Request-ID", "")
    if isinstance(header, str) and _CORRELATION_ID.fullmatch(header):
        return header
    return str(uuid4())


def _summaries_for(projections) -> dict[int, str]:
    """Load stored summaries for a projection batch."""
    user_ids = tuple(row.user_id for row in projections)
    if not user_ids:
        return {}
    return dict(
        ExpertProfile.objects.filter(user_id__in=user_ids).values_list(
            "user_id", "contribution_summary"
        )
    )


def _serialize_projection_row(projection, *, summaries: dict[int, str]) -> dict[str, object]:
    """Serialize one list/search row without contact data."""
    from methodology.services.expert_text import category_label, format_karma

    return {
        "username": projection.username,
        "name": projection.display_name,
        "total_karma": projection.total_points,
        "formatted_karma": format_karma(projection.total_points),
        "primary_category": category_label(projection.primary_category)
        if projection.primary_category
        else "",
        "summary": summaries.get(projection.user_id) or "",
    }


def _json_safe_detail(detail: dict[str, object]) -> dict[str, object]:
    """Convert tuples in detail payloads to lists for JSON encoding."""
    converted = dict(detail)
    for key in ("source_rows", "category_rows", "public_playbook_titles"):
        if key in converted and isinstance(converted[key], tuple):
            converted[key] = list(converted[key])
    return converted