"""
Playbook views for CRUDV operations.

Provides views for listing, creating, viewing, editing, and deleting playbooks.
Includes a 3-step creation wizard and export/import functionality.
"""

from __future__ import annotations

import json
import logging
from decimal import Decimal
from typing import TYPE_CHECKING
from uuid import uuid4

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.http import Http404, HttpRequest, HttpResponseRedirect
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from methodology.forms.playbook_forms import (
    PlaybookBasicInfoForm,
    PlaybookPublishingForm,
    PlaybookWorkflowForm,
)
from methodology.models import Playbook
from methodology.services.copy_prompt_service import CopyPromptService
from methodology.services.expert_text import (
    LIST_CATEGORY_ALL,
    category_label,
    category_pill_options,
    format_karma,
    resolve_list_category,
)
from methodology.services.karma_service import AWARD_CORRELATION_ID
from methodology.services.playbook_service import PlaybookService
from methodology.services.workflow_service import WorkflowService
from methodology.utils.guest_auth import guest_read_or_login_required
from methodology.utils.playbook_access import playbook_readable_or_404

if TYPE_CHECKING:
    from methodology.services.playbook_service import ReleaseOutcome

logger = logging.getLogger(__name__)

# ─── NO ORM IN VIEWS ────────────────────────────────────────────────────────
# Views are thin controllers. NEVER query the ORM directly here.
# All data access must go through services in methodology/services/.
# Both views and MCP tools drink from the same service well.
# ────────────────────────────────────────────────────────────────────────────


def _wizard_review_context(wizard_data, form):
    """
    Build the step-3 template context, including the category label.

    :param wizard_data: Session dict from steps 1–2. Example: {"category": "data_science"}
    :param form: Publishing form instance
    :return: Template context dict. Example: {"category_label": "Data Science"}
    """
    category = wizard_data.get("category", "")
    return {
        "wizard_data": wizard_data,
        "form": form,
        "category_label": Playbook.label_for_category(category),
    }


def _wizard_skip_requested(post_data) -> bool:
    """Return True when Step 2 POST explicitly skips workflow creation."""
    raw = (post_data.get("skip") or "").strip().lower()
    return raw in ("true", "1", "on", "yes")


def _workflows_from_step2_form(cleaned_data: dict, *, skipped: bool) -> list[dict]:
    """Build session-safe workflow payloads from Step 2 form data."""
    if skipped:
        return []
    name = (cleaned_data.get("workflow_name") or "").strip()
    if not name:
        return []
    description = (cleaned_data.get("workflow_description") or "").strip()
    return [{"name": name, "description": description}]


def _create_wizard_workflows(playbook: Playbook, workflows_data: list) -> None:
    """Persist workflows collected during the creation wizard."""
    for index, item in enumerate(workflows_data, start=1):
        if isinstance(item, dict):
            name = (item.get("name") or "").strip()
            description = (item.get("description") or "").strip()
        else:
            name = str(item).strip()
            description = ""
        if not name:
            continue
        WorkflowService.create_workflow(
            playbook,
            name=name,
            description=description,
            order=index,
        )
        logger.info(
            "Wizard created workflow %r for playbook id=%s order=%s",
            name,
            playbook.pk,
            index,
        )


# ==================== LIST ====================


@guest_read_or_login_required
def playbook_list(request):
    """
    List playbooks visible to the current user (owned + public by others + team-shared).

    Anonymous guests see released public playbooks only.
    Optional ``?category=`` filters the card grid like Experts.

    Template: playbooks/list.html
    Context:
        playbooks — owned playbooks (authenticated only)
        public_playbooks — browsable public playbooks
        team_playbooks — playbooks shared via team membership
        has_playbooks — True when any list is non-empty
        is_guest_browse — True for anonymous session
        category_options — shared pill row
        selected_category / selected_category_label — active filter

    :param request: Django request object
    :return: Rendered list template
    """
    category = resolve_list_category(request.GET.get("category"))
    category_options = category_pill_options(
        category,
        list_path=reverse("playbook_list"),
        test_id_prefix="playbooks-category",
    )
    selected_label = (
        "All categories"
        if category == LIST_CATEGORY_ALL
        else category_label(category)
    )
    if not request.user.is_authenticated:
        public_playbooks = _filter_by_category(
            PlaybookService.list_public_playbooks_for_guest(), category
        )
        has_playbooks = bool(public_playbooks)
        logger.info(
            "Anonymous guest browsing playbooks list count=%s category=%s",
            len(public_playbooks),
            category,
        )
        return render(
            request,
            "playbooks/list.html",
            {
                "playbooks": [],
                "public_playbooks": public_playbooks,
                "team_playbooks": [],
                "has_playbooks": has_playbooks,
                "is_guest_browse": True,
                "category_options": category_options,
                "selected_category": category,
                "selected_category_label": selected_label,
            },
        )

    playbooks = _filter_by_category(
        PlaybookService.list_playbooks(author=request.user), category
    )
    public_playbooks = _filter_by_category(
        PlaybookService.list_public_playbooks(request.user), category
    )
    team_playbooks = _filter_by_category(
        PlaybookService.list_team_playbooks_for_user(request.user), category
    )
    has_playbooks = bool(playbooks or public_playbooks or team_playbooks)
    logger.info(
        "User %s viewing playbook list (%s owned, %s public by others, %s team, "
        "has_any=%s category=%s)",
        request.user.username,
        len(playbooks),
        len(public_playbooks),
        len(team_playbooks),
        has_playbooks,
        category,
    )
    return render(
        request,
        "playbooks/list.html",
        {
            "playbooks": playbooks,
            "public_playbooks": public_playbooks,
            "team_playbooks": team_playbooks,
            "has_playbooks": has_playbooks,
            "is_guest_browse": False,
            "category_options": category_options,
            "selected_category": category,
            "selected_category_label": selected_label,
        },
    )


def _filter_by_category(playbooks: list, category: str) -> list:
    """Keep playbooks in the selected category, or all when unfiltered.

    :param playbooks: Service-returned playbook rows. Example: [Junior Edda]
    :param category: Slug or ``all``. Example: "design"
    :return: Filtered list. Example: design-only rows
    """
    if category == LIST_CATEGORY_ALL:
        return list(playbooks)
    return [pb for pb in playbooks if getattr(pb, "category", None) == category]


# ==================== CREATE WIZARD ====================


@login_required
def playbook_create(request):
    """
    Step 1 of the playbook creation wizard (basic info).

    GET: Render step-1 form.
    POST: Validate and store in session; redirect to step 2.

    :param request: Django request object
    :return: Rendered step-1 form or redirect
    """
    if request.method == "POST":
        form = PlaybookBasicInfoForm(request.POST)

        if form.is_valid():
            name = form.cleaned_data["name"]

            # Check for duplicate name (requires user context, not in form)
            if PlaybookService.author_has_playbook_named(request.user, name):
                form.add_error("name", "A playbook with this name already exists")
                return render(
                    request, "playbooks/create_wizard_step1.html", {"form": form}
                )

            wizard_data = {
                "name": name,
                "description": form.cleaned_data["description"],
                "category": form.cleaned_data["category"],
                "visibility": form.cleaned_data.get("visibility", "private"),
                "tags": form.cleaned_data.get("tags", []),
            }
            request.session["wizard_data"] = wizard_data
            logger.info(
                f"Playbook wizard step 1 completed by {request.user.username}: '{name}'"
            )
            return redirect("playbook_create_step2")

        return render(request, "playbooks/create_wizard_step1.html", {"form": form})

    form = PlaybookBasicInfoForm()
    return render(request, "playbooks/create_wizard_step1.html", {"form": form})


@login_required
def playbook_create_step2(request):
    """
    Step 2 of the creation wizard (optional workflows).

    GET: Render step-2 form.
    POST: Store workflows in session; redirect to step 3.

    :param request: Django request object
    :return: Rendered step-2 form or redirect
    """
    wizard_data = request.session.get("wizard_data")
    if not wizard_data:
        return redirect("playbook_create")

    if request.method == "POST":
        form = PlaybookWorkflowForm(request.POST)
        if form.is_valid():
            skipped = _wizard_skip_requested(request.POST) or form.cleaned_data.get(
                "skip"
            )
            wizard_data["workflows"] = _workflows_from_step2_form(
                form.cleaned_data,
                skipped=skipped,
            )
            request.session["wizard_data"] = wizard_data
            logger.info(
                "Playbook wizard step 2 completed by %s: workflows=%s",
                request.user.username,
                len(wizard_data["workflows"]),
            )
            return redirect("playbook_create_step3")
        logger.warning(
            "Playbook wizard step 2 validation failed for %s: %s",
            request.user.username,
            form.errors,
        )
        return render(
            request,
            "playbooks/create_wizard_step2.html",
            {
                "wizard_data": wizard_data,
                "form": form,
            },
        )

    return render(
        request,
        "playbooks/create_wizard_step2.html",
        {
            "wizard_data": wizard_data,
            "form": PlaybookWorkflowForm(),
        },
    )


@login_required
def playbook_create_step3(request):
    """
    Step 3 (review and submit) of the creation wizard.

    GET: Show review/summary page.
    POST: Create the playbook and redirect to detail.

    :param request: Django request object
    :return: Rendered step-3 form or redirect to detail
    """
    wizard_data = request.session.get("wizard_data")
    if not wizard_data:
        return redirect("playbook_create")

    form = PlaybookPublishingForm()

    if request.method == "POST":
        form = PlaybookPublishingForm(request.POST)
        status = None
        if form.is_valid():
            status = form.cleaned_data["status"]
        elif request.POST.get("status") == "active":
            # Legacy clients/tests may still POST active (not shown in wizard UI).
            status = "active"
            logger.info(
                "Playbook wizard step 3 using legacy status=active for %s",
                request.user.username,
            )
        else:
            return render(
                request,
                "playbooks/create_wizard_step3.html",
                _wizard_review_context(wizard_data, form),
            )
        try:
            playbook = PlaybookService.create_playbook(
                name=wizard_data["name"],
                description=wizard_data["description"],
                category=wizard_data["category"],
                author=request.user,
                status=status,
                visibility=wizard_data.get("visibility", "private"),
            )
            if wizard_data.get("tags"):
                playbook.tags = wizard_data["tags"]
                playbook.save()

            _create_wizard_workflows(playbook, wizard_data.get("workflows") or [])

            del request.session["wizard_data"]
            messages.success(
                request, f"Playbook '{playbook.name}' created successfully!"
            )
            logger.info(
                f"Playbook '{playbook.name}' (id={playbook.pk}) created by {request.user.username}"
            )
            return redirect("playbook_detail", pk=playbook.pk)

        except ValidationError as e:
            messages.error(request, str(e.message))
            return render(
                request,
                "playbooks/create_wizard_step3.html",
                _wizard_review_context(wizard_data, form),
            )

    return render(
        request,
        "playbooks/create_wizard_step3.html",
        _wizard_review_context(wizard_data, form),
    )


# ==================== LEGACY ====================


@login_required
def playbook_add(request):
    """Legacy redirect to new creation wizard."""
    return redirect("playbook_create")


# ==================== DETAIL ====================


@guest_read_or_login_required
def _log_informer_variant(request: HttpRequest, playbook_pk: int) -> str:
    """Choose and log the "How to use Playbooks?" informer variant.

    Guests see the Register step; signed-in users already have an account.

    :param request: Current request. Example: anonymous GET of a public playbook.
    :param playbook_pk: Playbook being viewed. Example: 12
    :return: ``"guest"`` or ``"member"``.
    """
    variant = "member" if request.user.is_authenticated else "guest"
    logger.info("playbook_detail informer variant=%s playbook=%s", variant, playbook_pk)
    return variant


def _attach_workflow_copy_prompts(playbook_pk: int, workflows: list, base_url: str) -> None:
    """Attach ``copy_prompt_text`` to each workflow row for the Overview tab.

    :param playbook_pk: Playbook being viewed. Example: 12
    :param workflows: Workflow instances shown on the page (mutated in place).
    :param base_url: Absolute site root for the URLs inside each prompt.
    :return: None
    """
    CopyPromptService.attach_copy_prompts(
        workflows, lambda workflow: CopyPromptService.build_workflow_prompt(workflow, base_url)
    )
    logger.info(
        "playbook_detail workflow copy prompts attached count=%s playbook=%s",
        len(workflows),
        playbook_pk,
    )


def playbook_detail(request, pk):
    """
    Display playbook detail with Overview and Workflows tabs.

    Template: playbooks/detail.html
    Context: playbook, workflows, quick_stats, can_edit

    :param request: Django request object
    :param pk: Playbook primary key
    :return: Rendered detail template
    """
    playbook = playbook_readable_or_404(request, pk)
    workflows = WorkflowService.get_workflows_for_playbook(playbook.pk)
    quick_stats = playbook.get_quick_stats()
    can_edit = playbook.can_edit(request.user)

    from methodology.services.agent_service import AgentService

    agents = AgentService.list_agents_for_playbook(playbook.pk)
    from methodology.services.phase_service import PhaseService

    phases = PhaseService.list_phases(playbook.pk, request.user)
    user_label = request.user.username if request.user.is_authenticated else "anonymous"
    logger.info(
        "User %s viewing playbook '%s' (id=%s)",
        user_label,
        playbook.name,
        pk,
    )

    from django.urls import reverse

    from methodology.services.experts_service import ExpertsService
    from methodology.services.playbook_history_service import list_playbook_version_rows

    author_expert_url = None
    if ExpertsService.is_publicly_linkable(playbook.author_id):
        author_expert_url = reverse(
            "expert_detail", kwargs={"username": playbook.author.username}
        )

    informer_variant = _log_informer_variant(request, playbook.pk)
    _attach_workflow_copy_prompts(playbook.pk, workflows, request.build_absolute_uri('/'))

    context = {
        "playbook": playbook,
        "workflows": workflows,
        "informer_variant": informer_variant,
        "quick_stats": quick_stats,
        "can_edit": can_edit if request.user.is_authenticated else False,
        "agents": agents,
        "phases": phases,
        "version_history": list_playbook_version_rows(playbook),
        "is_guest_browse": not request.user.is_authenticated,
        "author_expert_url": author_expert_url,
    }
    if request.GET.get("embed") == "1":
        return render(request, "playbooks/_embed.html", context)
    return render(request, "playbooks/detail.html", context)


@login_required
def playbook_version_snapshot(request, pk, version_slug):
    """Pretty-print one historical ``PlaybookVersion.snapshot_data`` (S13)."""
    playbook = playbook_readable_or_404(request, pk)
    vn = Decimal(str(version_slug.replace("_", ".")))

    from methodology.services.playbook_history_service import (
        get_playbook_version_by_number,
    )

    pv = get_playbook_version_by_number(playbook, vn)
    if pv is None:
        raise Http404("Version snapshot not found")

    snapshot_raw = json.dumps(pv.snapshot_data, indent=2, sort_keys=True, default=str)
    return render(
        request,
        "playbooks/version_snapshot.html",
        {
            "playbook": playbook,
            "record": pv,
            "snapshot_json": snapshot_raw,
        },
    )


@login_required
def playbook_versions_compare(request, pk):
    """Split view of two snapshots (JSON) for HISTORY compare (S14)."""
    playbook = playbook_readable_or_404(request, pk)
    left_slug = request.GET.get("left", "").strip()
    right_slug = request.GET.get("right", "").strip()
    if not left_slug or not right_slug:
        raise Http404("Query params left and right (e.g. 1_0) are required")

    from methodology.services.playbook_history_service import (
        get_playbook_version_by_number,
    )

    v_left = Decimal(str(left_slug.replace("_", ".")))
    v_right = Decimal(str(right_slug.replace("_", ".")))
    pv_a = get_playbook_version_by_number(playbook, v_left)
    pv_b = get_playbook_version_by_number(playbook, v_right)
    if pv_a is None or pv_b is None:
        raise Http404("One or both snapshots are missing")

    left_json = json.dumps(pv_a.snapshot_data, indent=2, sort_keys=True, default=str)
    right_json = json.dumps(pv_b.snapshot_data, indent=2, sort_keys=True, default=str)

    return render(
        request,
        "playbooks/version_compare.html",
        {
            "playbook": playbook,
            "left_label": format(v_left, "f"),
            "right_label": format(v_right, "f"),
            "left_json": left_json,
            "right_json": right_json,
        },
    )


# ==================== EDIT ====================


@login_required
def playbook_edit(request, pk):
    """
    Edit a playbook.

    GET: Render edit form with current values.
    POST: Validate and update; redirect to detail on success.

    :param request: Django request object
    :param pk: Playbook primary key
    :return: Rendered edit form or redirect
    """
    playbook = get_object_or_404(Playbook, pk=pk)

    if not playbook.can_edit(request.user):
        messages.error(request, "You don't have permission to edit this playbook.")
        return redirect("playbook_detail", pk=pk)

    if request.method == "POST":
        name = request.POST.get("name", "").strip()
        description = request.POST.get("description", "").strip()
        category = request.POST.get("category", "").strip()
        visibility = request.POST.get("visibility", "").strip()
        tags_raw = request.POST.get("tags", "").strip()
        tags = [t.strip() for t in tags_raw.split(",") if t.strip()]

        if not name:
            return render(
                request,
                "playbooks/edit.html",
                {
                    "playbook": playbook,
                    "errors": {"name": "Name is required"},
                    "form_data": request.POST,
                    "tags_string": tags_raw,
                },
            )

        try:
            PlaybookService.update_playbook(
                pk,
                name=name,
                description=description,
                category=category,
                visibility=visibility,
                tags=tags,
            )
            messages.success(request, f"Playbook '{name}' updated successfully!")
            logger.info(f"Playbook {pk} updated by {request.user.username}")
            return redirect("playbook_detail", pk=pk)
        except ValidationError as e:
            err_msg = e.messages[0] if getattr(e, "messages", None) else str(e)
            return render(
                request,
                "playbooks/edit.html",
                {
                    "playbook": playbook,
                    "errors": {"name": err_msg},
                    "form_data": request.POST,
                    "tags_string": request.POST.get("tags", ""),
                },
            )

    return render(
        request,
        "playbooks/edit.html",
        {
            "playbook": playbook,
            "errors": {},
            "form_data": {},
            "tags_string": ", ".join(playbook.tags) if playbook.tags else "",
        },
    )


# ==================== DELETE ====================


@login_required
def playbook_delete_confirm(request, pk):
    """
    Return delete confirmation modal partial (loaded via HTMX).

    :param request: Django request object
    :param pk: Playbook primary key
    :return: Rendered modal partial
    """
    playbook = get_object_or_404(Playbook, pk=pk)

    if not playbook.is_owned_by(request.user):
        messages.error(request, "You don't have permission to delete this playbook.")
        return redirect("playbook_list")

    return render(request, "playbooks/delete_modal.html", {"playbook": playbook})


@login_required
def playbook_delete(request, pk):
    """
    Delete a playbook (POST only). GET redirects to detail.

    :param request: Django request object
    :param pk: Playbook primary key
    :return: Redirect to playbook list (on POST) or detail (on GET)
    """
    playbook = get_object_or_404(Playbook, pk=pk)

    if request.method != "POST":
        return redirect("playbook_detail", pk=pk)

    if not playbook.is_owned_by(request.user):
        messages.error(request, "You don't have permission to delete this playbook.")
        return redirect("playbook_list")

    name = playbook.name
    PlaybookService.delete_playbook(pk)
    messages.success(request, f"Playbook '{name}' deleted successfully.")
    logger.info(f"Playbook '{name}' (id={pk}) deleted by {request.user.username}")
    return redirect("playbook_list")


# ==================== ACTIONS ====================


@login_required
@require_POST
def playbook_release(request: HttpRequest, pk: int) -> HttpResponseRedirect:
    """Publish the next major version and display feedback on playbook detail.

    :param request: Release POST with notes. Example: Nora publishing her draft.
    :param pk: Target playbook ID. Example: 6302.
    :return: Redirect to the target. Example: /playbooks/6302/.
    :raises Http404: If the playbook does not exist.
    """
    get_object_or_404(Playbook, pk=pk)
    try:
        _release_with_karma_message(request, pk)
    except PermissionError:
        messages.error(request, "You don't have permission to release this playbook.")
    except ValidationError as e:
        if getattr(e, "error_dict", None):
            for errs in e.error_dict.values():
                for msg in errs:
                    messages.error(request, str(msg))
        elif getattr(e, "messages", False):
            for msg in e.messages:
                messages.error(request, msg)
        else:
            messages.error(request, str(e.message))
    return redirect("playbook_detail", pk=pk)


@login_required
def playbook_export(request, pk):
    """
    Export playbook as JSON (download).

    :param request: Django request object
    :param pk: Playbook primary key
    :return: JSON file download response
    """
    from django.http import JsonResponse
    from django.utils.text import slugify

    playbook = get_object_or_404(Playbook, pk=pk)
    if not playbook.is_owned_by(request.user):
        messages.error(request, "You don't have permission to export this playbook.")
        logger.info(
            "User %s denied export on playbook id=%s (not owner)",
            request.user.username,
            pk,
        )
        return redirect("playbook_list")

    logger.info(f"User {request.user.username} exporting playbook {pk}")

    data = {
        "id": playbook.pk,
        "name": playbook.name,
        "description": playbook.description,
        "category": playbook.category,
        "version": str(playbook.version),
        "status": playbook.status,
    }
    filename = f"{slugify(playbook.name)}.json"
    response = JsonResponse(data)
    response["Content-Disposition"] = f'attachment; filename="{filename}"'
    return response


@login_required
def playbook_duplicate(request, pk):
    """
    Duplicate a playbook. Accepts optional new_name in POST body.

    :param request: Django request object
    :param pk: Playbook primary key
    :return: Redirect to new playbook
    """
    playbook = get_object_or_404(Playbook, pk=pk)
    new_name = (
        request.POST.get("new_name", f"Copy of {playbook.name}").strip()
        or f"Copy of {playbook.name}"
    )

    try:
        duplicate = PlaybookService.duplicate_playbook(pk, new_name, request.user)
        messages.success(request, f"Playbook duplicated as '{duplicate.name}'.")
        return redirect("playbook_detail", pk=duplicate.pk)
    except ValidationError as e:
        messages.error(request, str(e.message))
        return redirect("playbook_detail", pk=pk)


@login_required
def playbook_toggle_status(request, pk):
    """
    Toggle playbook status between active and disabled.

    :param request: Django request object
    :param pk: Playbook primary key
    :return: Redirect to playbook detail
    """
    playbook = get_object_or_404(Playbook, pk=pk)

    if not playbook.is_owned_by(request.user):
        messages.error(
            request, "You don't have permission to change this playbook's status."
        )
        return redirect("playbook_detail", pk=pk)

    new_status = "disabled" if playbook.status == "active" else "active"
    PlaybookService.update_playbook(pk, status=new_status)
    messages.success(request, f"Playbook status changed to '{new_status}'.")
    logger.info(
        f"Playbook {pk} status toggled to {new_status} by {request.user.username}"
    )
    return redirect("playbook_detail", pk=pk)


# ==================== RELEASE HELPERS ====================


def _release_request_correlation_id(request: HttpRequest) -> str:
    """Use a bounded safe request identifier or generate a new UUID.

    :param request: Incoming release request. Example: POST with X-Request-ID.
    :return: Safe trace identifier. Example: "release-01" or a generated UUID.
    """
    request_id = getattr(request, "request_id", None) or request.headers.get(
        "X-Request-ID"
    )
    if isinstance(request_id, str) and AWARD_CORRELATION_ID.fullmatch(request_id):
        return request_id
    return str(uuid4())


def _first_release_success_message(outcome: ReleaseOutcome) -> str | None:
    """Format an earned message only for the newly created first-release award.

    :param outcome: Successful domain result. Example: Nora's new 5000 award.
    :return: Exact escaped-by-template text or None. Example:
        "You earned 5,000 Karma for releasing Accessible Workshop Starter".
    :raises ValueError: If an outcome claims a new award without a valid award row.
    """
    if not outcome.first_release_award.created:
        return None
    award = outcome.first_release_award.award
    if award is None:
        raise ValueError("A newly created first-release award requires its ledger row.")
    return (
        f"You earned {format_karma(award.points)} Karma for releasing "
        f"{outcome.playbook.name}"
    )


def _release_with_karma_message(request: HttpRequest, playbook_id: int) -> Playbook:
    """Run publication and add its normal success/earned message after success.

    :param request: Authenticated POST request. Example: Nora's release.
    :param playbook_id: Existing route target. Example: 6302.
    :return: Published target. Example: released playbook 6302 at v1.0.
    :raises PermissionError: If the actor is not the owner.
    :raises ValidationError: If publication or award validation fails.
    """
    correlation_id = _release_request_correlation_id(request)
    request.request_id = correlation_id
    trace = (
        f"playbook_id={playbook_id} actor_id={request.user.pk} "
        f"correlation_id={correlation_id}"
    )
    logger.info("_release_with_karma_message | entry | %s", trace)
    outcome = PlaybookService.release_playbook_with_award(
        playbook_id,
        request.user,
        description=request.POST.get("release_description", ""),
        correlation_id=correlation_id,
    )
    earned_message = _first_release_success_message(outcome)
    messages.success(request, earned_message or "Playbook released.")
    logger.info(
        "_release_with_karma_message | exit | earned_message=%s %s",
        str(earned_message is not None).lower(),
        trace,
    )
    return outcome.playbook
