"""Integration coverage for the one-off expert profile backfill command."""

from __future__ import annotations

from decimal import Decimal
from io import StringIO

import pytest
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db.models import Sum
from django.test import override_settings
from django.utils import timezone

from methodology.models import (
    Activity,
    ExpertProfile,
    KarmaAward,
    PipChange,
    Playbook,
    PlaybookVersion,
    ProcessImprovementProposal,
    VersionSource,
    Workflow,
)
from methodology.services.karma_service import KarmaService
from tests.support.scripted_llm import ScriptedLLM

pytestmark = pytest.mark.django_db

_PARAGRAPH = "Nora maintains the workshop starter."


def _author(username: str):
    """Create one named contributor.

    :param username: Account name. Example: "backfill_release".
    :return: Persisted user. Example: User(username="backfill_release").
    """
    return get_user_model().objects.create_user(
        username=username, password="backfill-test-pass"
    )


def _released_playbook(author, *, name: str, snapshot_category: str) -> Playbook:
    """Create a released playbook and its v1.0 publication receipt.

    :param author: Playbook author. Example: nora.
    :param name: Unique playbook name. Example: "Workshop starter".
    :param snapshot_category: Category stored on the receipt. Example: "product".
    :return: Released playbook. Example: Playbook(status="released").
    """
    playbook = Playbook.objects.create(
        name=name,
        description="Released before the expert ledger existed.",
        category="product",
        visibility="private",
        status="released",
        version=Decimal("1.0"),
        author=author,
    )
    PlaybookVersion.objects.create(
        playbook=playbook,
        version_number=Decimal("1.0"),
        snapshot_data={
            "category": snapshot_category,
            "before_release": {"status": "draft"},
        },
        change_summary="Initial release",
        is_major=True,
        source=VersionSource.RELEASE,
        created_by=author,
    )
    return playbook


def _accepted_changes(author) -> tuple[PipChange, PipChange]:
    """Create one accepted ADD Activity and one accepted ALTER.

    :param author: PIP creator and playbook author. Example: nora.
    :return: ADD then ALTER changes. Example: (add_change, alter_change).
    """
    playbook = Playbook.objects.create(
        name=f"Accepted changes {author.username}",
        description="Released playbook with historical accepted changes.",
        category="design",
        visibility="private",
        status="released",
        version=Decimal("2.0"),
        author=author,
    )
    workflow = Workflow.objects.create(
        name="Delivery",
        description="Deliver the change.",
        playbook=playbook,
        order=1,
    )
    activity = Activity.objects.create(
        workflow=workflow,
        name="Review the draft",
        guidance="Read the draft.",
        order=1,
    )
    pip = ProcessImprovementProposal.objects.create(
        playbook=playbook,
        title="Record accepted changes",
        summary="Historical acceptance.",
        status=ProcessImprovementProposal.STATUS_ACCEPTED,
        created_by=author,
    )
    add = PipChange.objects.create(
        pip=pip,
        change_type=PipChange.CHANGE_ADD,
        entity_type=PipChange.ENTITY_ACTIVITY,
        order=1,
        name="Confirm access",
        content="Confirm access needs.",
        admin_decision=PipChange.ADMIN_ACCEPT,
    )
    alter = PipChange.objects.create(
        pip=pip,
        change_type=PipChange.CHANGE_ALTER,
        entity_type=PipChange.ENTITY_ACTIVITY,
        order=2,
        name="Review the draft",
        content="Read the revised draft.",
        target_id=activity.pk,
        admin_decision=PipChange.ADMIN_ACCEPT,
    )
    receipt = PlaybookVersion.objects.create(
        playbook=playbook,
        pip=pip,
        version_number=Decimal("2.0"),
        snapshot_data={
            "pip_id": pip.pk,
            "playbook_name": playbook.name,
            "version_before": "1.0",
            "version_after": "2.0",
            "accepted_change_ids": [add.pk, alter.pk],
            "category": "design",
        },
        change_summary="Accepted historical changes",
        is_major=True,
        source=VersionSource.PIP_SOURCE,
        created_by=author,
    )
    pip.decided_at = receipt.created_at
    pip.save(update_fields=["decided_at"])
    return add, alter


def _run(**kwargs) -> str:
    """Run the backfill command and return its stdout.

    :param kwargs: call_command options. Example: usernames="nora".
    :return: Captured stdout. Example: "nora released_playbooks=1 ...".
    """
    stdout = StringIO()
    call_command("backfill_expert_profiles", stdout=stdout, **kwargs)
    return stdout.getvalue()


def test_backfill_expert_profiles_dry_run_writes_nothing() -> None:
    """A default run reports the first-release award and inserts no rows.

    :return: None. Example: None.
    :raises AssertionError: If the dry-run writes karma or a profile.
    """
    author = _author("backfill_dry_run")
    playbook = _released_playbook(
        author, name="Dry-run workshop", snapshot_category="product"
    )

    output = _run(usernames=author.username)

    assert f"{author.username} released_playbooks=1" in output
    assert "accepted_major=0 accepted_minor=0" in output
    assert "points_to_create=5000 points_present=0 summary=no" in output
    assert not KarmaAward.objects.filter(
        event_identity=f"first_release:{playbook.pk}"
    ).exists()
    assert not ExpertProfile.objects.filter(user=author).exists()


def test_backfill_expert_profiles_apply_creates_one_first_release_award() -> None:
    """Apply creates the 5000-point release award and an empty profile.

    :return: None. Example: None.
    :raises AssertionError: If the award, profile, or point total differs.
    """
    author = _author("backfill_release")
    playbook = _released_playbook(
        author, name="Released workshop", snapshot_category="product"
    )

    _run(usernames=author.username, apply=True)

    award = KarmaAward.objects.get(recipient=author)
    assert award.event_identity == f"first_release:{playbook.pk}"
    assert award.points == 5000
    assert award.source_kind == KarmaAward.SourceKind.RELEASE
    assert award.category == "product"
    profile = ExpertProfile.objects.get(user=author)
    assert profile.summary_status == ExpertProfile.SummaryStatus.NEVER
    assert profile.contribution_summary == ""
    assert profile.summary_error_code == ""
    assert not KarmaAward.objects.filter(
        recipient=author, source_kind__in=("consumption", "learning")
    ).exists()


def test_backfill_expert_profiles_second_apply_does_not_add_another_award() -> None:
    """A second apply keeps the original first-release row.

    :return: None. Example: None.
    :raises AssertionError: If a second award or profile is inserted.
    """
    author = _author("backfill_replay")
    playbook = _released_playbook(
        author, name="Replay workshop", snapshot_category="product"
    )

    _run(usernames=author.username, apply=True)
    second = _run(usernames=author.username, apply=True)

    assert "points_to_create=0 points_present=5000" in second
    assert (
        KarmaAward.objects.filter(
            event_identity=f"first_release:{playbook.pk}"
        ).count()
        == 1
    )
    assert ExpertProfile.objects.filter(user=author).count() == 1


def test_backfill_expert_profiles_apply_skips_blank_category_release() -> None:
    """A legacy receipt with a blank category does not invent a product award.

    :return: None. Example: None.
    :raises AssertionError: If a release award is created from the current category.
    """
    author = _author("backfill_blank")
    playbook = _released_playbook(
        author, name="Blank category workshop", snapshot_category=""
    )

    _run(usernames=author.username, apply=True)

    assert not KarmaAward.objects.filter(playbook_id_snapshot=playbook.pk).exists()
    assert playbook.category == "product"


def test_backfill_retrospective_release_uses_current_category_without_v1_receipt() -> None:
    """Released books without a v1.0 receipt get one award from current category.

    :return: None. Example: None.
    :raises AssertionError: If the award category, points, or replay count differs.
    """
    author = _author("backfill_retro")
    playbook = Playbook.objects.create(
        name="Legacy high version",
        description="Released before Experts ledger receipts existed.",
        category="data_science",
        visibility="public",
        status="released",
        version=Decimal("30.8"),
        author=author,
    )
    PlaybookVersion.objects.create(
        playbook=playbook,
        version_number=Decimal("30.8"),
        snapshot_data={"note": "bump only"},
        change_summary="Historical bump",
        is_major=True,
        source=VersionSource.AUTHOR,
        created_by=author,
    )

    output = _run(usernames=author.username, apply=True)
    second = _run(usernames=author.username, apply=True)

    assert "points_to_create=5000" in output
    assert "points_to_create=0 points_present=5000" in second
    award = KarmaAward.objects.get(recipient=author)
    assert award.event_identity == f"first_release:{playbook.pk}"
    assert award.points == 5000
    assert award.source_kind == KarmaAward.SourceKind.RELEASE
    assert award.category == "data_science"
    assert award.playbook_id_snapshot == playbook.pk
    assert ExpertProfile.objects.filter(user=author).count() == 1
    assert KarmaAward.objects.filter(recipient=author).count() == 1


def test_backfill_expert_profiles_apply_awards_accepted_add_and_alter() -> None:
    """Accepted ADD Activity is 500 and accepted ALTER is 100, once each.

    :return: None. Example: None.
    :raises AssertionError: If identities, points, or consumption rows differ.
    """
    author = _author("backfill_changes")
    add, alter = _accepted_changes(author)

    _run(usernames=author.username, apply=True)

    awards = {
        award.event_identity: award
        for award in KarmaAward.objects.filter(recipient=author)
    }
    playbook_id = add.pip.playbook_id
    assert set(awards) == {
        f"first_release:{playbook_id}",
        f"accepted_change:{add.pk}",
        f"accepted_change:{alter.pk}",
    }
    assert awards[f"first_release:{playbook_id}"].points == 5000
    assert awards[f"first_release:{playbook_id}"].category == "design"
    assert (awards[f"accepted_change:{add.pk}"].source_kind, awards[f"accepted_change:{add.pk}"].points) == (
        KarmaAward.SourceKind.MAJOR,
        500,
    )
    assert (
        awards[f"accepted_change:{alter.pk}"].source_kind,
        awards[f"accepted_change:{alter.pk}"].points,
    ) == (KarmaAward.SourceKind.MINOR, 100)
    assert awards[f"accepted_change:{add.pk}"].category == "design"
    assert not KarmaAward.objects.filter(
        recipient=author,
        source_kind__in=(
            KarmaAward.SourceKind.CONSUMPTION,
            KarmaAward.SourceKind.LEARNING,
        ),
    ).exists()


def test_backfill_replays_legacy_partial_pip_for_submitter() -> None:
    """Replay a legacy publication with only the stored accepted decisions."""
    submitter = _author("legacy_submitter")
    add, alter = _accepted_changes(submitter)
    pip = add.pip
    Playbook.objects.filter(pk=pip.playbook_id).update(
        author=_author("legacy_playbook_owner")
    )
    pip.status = pip.STATUS_ACCEPTED_PARTIAL
    pip.save(update_fields=["status"])
    alter.admin_decision = PipChange.ADMIN_REJECT
    alter.save(update_fields=["admin_decision"])
    _remove_legacy_receipt_fields(pip)

    assert (
        KarmaService.award_accepted_changes(pip=pip, correlation_id="live-test") == ()
    )
    preview = _run(usernames=submitter.username)
    assert "accepted_major=1 accepted_minor=0 points_to_create=500" in preview
    assert not ExpertProfile.objects.filter(user=submitter).exists()
    assert not KarmaAward.objects.filter(recipient=submitter).exists()

    _run(usernames=submitter.username, apply=True)
    award = KarmaAward.objects.get(recipient=submitter)
    assert award.event_identity == f"accepted_change:{add.pk}"
    assert (award.category, award.points, award.occurred_at) == (
        "design",
        500,
        pip.decided_at,
    )
    assert ExpertProfile.objects.filter(user=submitter).count() == 1

    Playbook.objects.filter(pk=pip.playbook_id).update(category="product")
    rerun = _run(usernames=submitter.username, apply=True)
    assert "points_to_create=0 points_present=500" in rerun
    assert KarmaAward.objects.get(recipient=submitter).category == "design"


def test_backfill_completes_partially_recorded_pip() -> None:
    """Retry restores a missing award and preserves the original award."""
    submitter = _author("partial_ledger")
    add, alter = _accepted_changes(submitter)
    _run(usernames=submitter.username, apply=True)
    original = KarmaAward.objects.get(change_id_snapshot=add.pk)
    KarmaAward.objects.filter(change_id_snapshot=alter.pk).delete()

    output = _run(usernames=submitter.username, apply=True)

    assert "points_to_create=100 points_present=5500" in output
    assert KarmaAward.objects.get(change_id_snapshot=add.pk).pk == original.pk
    assert KarmaAward.objects.get(change_id_snapshot=alter.pk).points == 100


@pytest.mark.parametrize("invalid_snapshot", [{"category": "design"}, {"pip_id": -1}])
def test_backfill_rejects_invalid_legacy_publication(invalid_snapshot: dict) -> None:
    """A partially populated modern receipt or mismatched PIP stays ineligible."""
    author = _author("invalid_legacy_receipt")
    add, _alter = _accepted_changes(author)
    _remove_legacy_receipt_fields(add.pip, **invalid_snapshot)

    output = _run(usernames=author.username, apply=True)

    assert "accepted_major=0 accepted_minor=0" in output
    assert not KarmaAward.objects.filter(change_id_snapshot__isnull=False).exists()


def _remove_legacy_receipt_fields(pip: ProcessImprovementProposal, **overrides) -> None:
    """Reproduce the PIP publication snapshot emitted before Experts released."""
    receipt = pip.playbook_versions.get()
    receipt.snapshot_data.pop("accepted_change_ids")
    receipt.snapshot_data.pop("category")
    receipt.snapshot_data.update(overrides)
    receipt.save(update_fields=["snapshot_data"])


def test_backfill_expert_profiles_summaries_without_provider_writes_nothing() -> None:
    """Missing Anthropic and override settings abort before any ledger write.

    :return: None. Example: None.
    :raises AssertionError: If the command writes or returns success.
    """
    author = _author("backfill_no_port")
    playbook = _released_playbook(
        author, name="No-port workshop", snapshot_category="product"
    )

    with (
        override_settings(CONTRIBUTION_SUMMARY_LLM=None, GALDR_USE_ANTHROPIC=False),
        pytest.raises(CommandError, match="Anthropic key or contribution summary override"),
    ):
        _run(usernames=author.username, apply=True, summaries=True)

    assert not KarmaAward.objects.filter(
        event_identity=f"first_release:{playbook.pk}"
    ).exists()
    assert not ExpertProfile.objects.filter(user=author).exists()


def test_backfill_expert_profiles_summaries_with_scripted_port_stores_paragraph() -> None:
    """A scripted port stores the validated paragraph and success status.

    :return: None. Example: None.
    :raises AssertionError: If the stored prose, status, or correlation differs.
    """
    author = _author("backfill_summary")
    llm = ScriptedLLM([_PARAGRAPH])

    with override_settings(CONTRIBUTION_SUMMARY_LLM=llm, GALDR_USE_ANTHROPIC=False):
        _run(usernames=author.username, apply=True, summaries=True)

    profile = ExpertProfile.objects.get(user=author)
    assert profile.contribution_summary == _PARAGRAPH
    assert profile.summary_status == ExpertProfile.SummaryStatus.SUCCESS
    assert profile.summary_error_code == ""
    assert profile.last_summary_correlation_id == f"backfill-{author.username}"
    assert profile.summary_updated_at is not None
    assert llm.calls
    assert not KarmaAward.objects.filter(
        recipient=author, source_kind__in=("consumption", "learning")
    ).exists()


def test_backfill_updates_karma_and_profile_for_existing_contributions() -> None:
    """A contributor who already published work gets Karma and an extended profile.

    :return: None. Example: None.
    :raises AssertionError: If Karma stays empty or the stored paragraph is unchanged.
    """
    author = get_user_model().objects.create_user(
        username="backfill_existing",
        password="backfill-test-pass",
        first_name="Alex",
    )
    playbook = _released_playbook(
        author, name="Workshop starter", snapshot_category="product"
    )
    playbook.visibility = "public"
    playbook.save(update_fields=["visibility"])
    add, alter = _accepted_changes(author)
    prior = "Alex's contributions cover workshop facilitation."
    ExpertProfile.objects.create(
        user=author,
        contribution_summary=prior,
        summary_status=ExpertProfile.SummaryStatus.SUCCESS,
        summary_updated_at=timezone.now(),
        last_summary_correlation_id="prior-alex",
    )
    updated = (
        "Alex's contributions cover workshop facilitation and design review, "
        "demonstrating a structured way to check work before release."
    )
    llm = ScriptedLLM([updated])

    assert _karma(author.pk) == 0
    with override_settings(CONTRIBUTION_SUMMARY_LLM=llm, GALDR_USE_ANTHROPIC=False):
        output = _run(usernames=author.username, apply=True, summaries=True)

    # Workshop starter (v1.0 receipt) + accepted-changes book (retrospective) + PIP awards.
    assert "points_to_create=10600" in output
    assert _karma(author.pk) == 10600
    assert KarmaAward.objects.filter(
        recipient=author, event_identity=f"first_release:{playbook.pk}", points=5000
    ).exists()
    assert KarmaAward.objects.filter(
        recipient=author,
        event_identity=f"first_release:{add.pip.playbook_id}",
        points=5000,
        category="design",
    ).exists()
    assert KarmaAward.objects.filter(
        recipient=author, event_identity=f"accepted_change:{add.pk}", points=500
    ).exists()
    assert KarmaAward.objects.filter(
        recipient=author, event_identity=f"accepted_change:{alter.pk}", points=100
    ).exists()
    profile = ExpertProfile.objects.get(user=author)
    assert profile.contribution_summary == updated
    assert profile.summary_status == ExpertProfile.SummaryStatus.SUCCESS
    assert profile.last_summary_correlation_id == f"backfill-{author.username}"


def _karma(user_id: int) -> int:
    """Sum stored Karma for one account.

    :param user_id: Account id. Example: 4.
    :return: Point total. Example: 5600.
    """
    total = KarmaAward.objects.filter(recipient_id=user_id).aggregate(total=Sum("points"))
    return int(total["total"] or 0)
