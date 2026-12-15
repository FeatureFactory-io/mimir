"""Live UAT: Daniel Ortiz release, PIP submit, and accepted playbook extension.

Uses mimir.settings.dev so the Anthropic key in .env is the real provider.
Does not print credentials.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "mimir.settings.dev")
os.environ.pop("DATABASE_URL", None)

import django

django.setup()

from django.conf import settings
from django.contrib.auth import get_user_model
from django.db.models import Sum

from methodology.models import (
    Activity,
    ExpertProfile,
    KarmaAward,
    PipChange,
    Playbook,
    ProcessImprovementProposal,
    Workflow,
)
from methodology.services.contribution_summary_factory import (
    build_contribution_summary_service,
)
from methodology.services.pip_admin_service import PIPAdminService
from methodology.services.pip_service import PIPService
from methodology.services.playbook_service import PlaybookService

PLAYBOOK_NAME = "UAT Design Token Contrast"
ACTIVITY_NAME = "Check token contrast"
CORRELATION_SUBMIT = "uat-dortiz-pip-20261204"
CORRELATION_EXTEND = "uat-dortiz-extend-20261204"


def _redact(text: str) -> str:
    secret = os.environ.get("ANTHROPIC_API_KEY", "")
    if secret:
        text = text.replace(secret, "[redacted]")
    return text


def _karma(user_id: int) -> int:
    total = KarmaAward.objects.filter(recipient_id=user_id).aggregate(total=Sum("points"))
    return int(total["total"] or 0)


def _summary(user_id: int) -> str:
    profile = ExpertProfile.objects.filter(user_id=user_id).first()
    if profile is None:
        return ""
    return profile.contribution_summary


def main() -> int:
    # .env names claude-sonnet-4-5, which this key's API rejects with 404.
    settings.GALDR_MODEL = "claude-sonnet-5-5"
    settings.GALDR_EAGER = True
    User = get_user_model()
    daniel = User.objects.get(username="dortiz")
    staff = User.objects.get(username="admin")
    before_karma = _karma(daniel.pk)
    before_summary = _summary(daniel.pk)
    report: dict[str, object] = {
        "anthropic_enabled": bool(settings.GALDR_USE_ANTHROPIC),
        "model": settings.GALDR_MODEL,
        "before_karma": before_karma,
        "before_summary_chars": len(before_summary),
    }
    if not settings.GALDR_USE_ANTHROPIC:
        report["error"] = "ANTHROPIC_API_KEY is not active in dev settings."
        _write(report)
        return 1

    released = _playbook(daniel)
    workflow = released.workflows.get(name="Review Tokens")
    after_release = _karma(daniel.pk)
    release_award = KarmaAward.objects.filter(
        recipient_id=daniel.pk,
        source_kind=KarmaAward.SourceKind.RELEASE,
        playbook_id_snapshot=released.pk,
    ).first()
    report["playbook_id"] = released.pk
    report["release_status"] = released.status
    report["release_version"] = str(released.version)
    report["karma_after_release"] = after_release
    report["release_delta"] = (
        release_award.points if release_award is not None else after_release - before_karma
    )

    pip, change = _pip(daniel, released, workflow)
    try:
        submitted = PIPService.submit_for_review(
            actor=daniel,
            pip=pip,
            correlation_id="uat-dortiz-pip-sonnet55",
        )
    except Exception as exc:
        report["submit_error"] = _redact(f"{type(exc).__name__}: {exc}")
        _write(report)
        return 1
    after_submit_summary = _summary(daniel.pk)
    report["pip_id"] = submitted.pk
    report["pip_status_after_submit"] = submitted.status
    report["summary_changed_on_submit"] = after_submit_summary != before_summary
    report["summary_after_submit_chars"] = len(after_submit_summary)
    report["summary_after_submit_excerpt"] = after_submit_summary[:280]

    if submitted.status != "reviewed":
        report["finalize_skipped"] = submitted.status
        _write(report)
        return 1
    finalized = PIPAdminService.finalize_pip(
        submitted,
        staff,
        decisions={change.pk: (PipChange.ADMIN_ACCEPT, "UAT accept")},
    )
    after_accept = _karma(daniel.pk)
    refresh = build_contribution_summary_service().refresh_for_subject(
        daniel.pk, CORRELATION_EXTEND
    )
    final_summary = _summary(daniel.pk)
    report["pip_status_after_accept"] = finalized.status
    report["activity_present"] = Activity.objects.filter(
        workflow__playbook=released, name=ACTIVITY_NAME
    ).exists()
    report["karma_after_accept"] = after_accept
    report["accept_delta"] = after_accept - after_release
    report["extend_refresh"] = refresh.outcome
    report["summary_updated_after_extend"] = refresh.summary_updated
    report["final_summary_excerpt"] = final_summary[:400]
    report["profile_mentions_playbook"] = PLAYBOOK_NAME in final_summary
    report["profile_mentions_activity"] = ACTIVITY_NAME in final_summary
    _write(report)
    ok = (
        report["release_delta"] > 0
        and report["accept_delta"] > 0
        and report["activity_present"]
        and report["summary_changed_on_submit"]
        and refresh.outcome == "success"
    )
    return 0 if ok else 2


def _playbook(daniel) -> Playbook:
    existing = Playbook.objects.filter(author=daniel, name=PLAYBOOK_NAME).first()
    if existing is not None:
        return existing
    playbook = PlaybookService.create_playbook(
        name=PLAYBOOK_NAME,
        description="Public UAT playbook for a token contrast review.",
        category="design",
        author=daniel,
        visibility="public",
    )
    Workflow.objects.create(
        playbook=playbook,
        name="Review Tokens",
        description="Check design tokens before release.",
        abbreviation="RTK",
        order=1,
    )
    return PlaybookService.release_playbook(
        playbook.pk,
        daniel,
        description="Initial public release for the Daniel Ortiz contribution proof.",
    )


def _pip(daniel, released: Playbook, workflow: Workflow) -> tuple:
    existing = (
        ProcessImprovementProposal.objects.filter(playbook=released, created_by=daniel)
        .order_by("-pk")
        .first()
    )
    if existing is not None and existing.status == ProcessImprovementProposal.STATUS_SUBMITTED:
        return existing, existing.changes.get(name=ACTIVITY_NAME)
    if existing is not None and existing.status == ProcessImprovementProposal.STATUS_DRAFT:
        return existing, existing.changes.get(name=ACTIVITY_NAME)
    pip = PIPService.create_draft_for_playbook(
        actor=daniel,
        playbook_id=released.pk,
        title="Add a token contrast check",
        summary="Extend the released token playbook with one public activity.",
    )
    change = PIPService.add_change(
        actor=daniel,
        pip=pip,
        change_type="ADD",
        entity_type="Activity",
        name=ACTIVITY_NAME,
        content="Record whether text on token swatches meets the contrast bar.",
        parent_workflow_id=workflow.pk,
    )
    return pip, change


def _write(report: dict[str, object]) -> None:
    path = ROOT / "tests" / "uat" / "dortiz-contribution-proof.result.json"
    path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    raise SystemExit(main())
