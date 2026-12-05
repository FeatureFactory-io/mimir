"""One-off replay of expert karma and optional contribution summaries.

Dry-run is the default. The command never migrates and never runs on import.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.db import DatabaseError, connection, transaction
from django.utils import timezone

from methodology.models import (
    EventChannel,
    ExpertProfile,
    KarmaAward,
    Playbook,
    PlaybookVersion,
    ProcessImprovementProposal,
    VersionSource,
)
from methodology.models.karma_award import CATEGORY_SLUGS
from methodology.services.contribution_summary_boundary import _CORRELATION_ID
from methodology.services.contribution_summary_factory import (
    build_contribution_summary_service,
    resolve_processing_llm,
)
from methodology.services.contribution_summary_service import ContributionSummaryService
from methodology.services.karma_service import (
    AWARD_CORRELATION_ID,
    FIRST_RELEASE_POINTS,
    FIRST_RELEASE_VERSION,
    AwardSpec,
    KarmaService,
)

logger = logging.getLogger(__name__)

_SEED_DATABASES = frozenset({"mimir.db", "mimir.dev.db"})
_ACCEPTED_STATUSES = (
    ProcessImprovementProposal.STATUS_ACCEPTED,
    ProcessImprovementProposal.STATUS_ACCEPTED_PARTIAL,
)
_COMMAND = "backfill_expert_profiles"
_MISSING_SUMMARY_PORT = "Anthropic key or contribution summary override is missing."


@dataclass(frozen=True)
class _BackfillPlan:
    """Counts and award specs for one named contributor.

    :param username: Operator-supplied account name. Example: "nora".
    :param user_id: Persisted user ID. Example: 42.
    :param released_playbooks: Authored released playbooks. Example: 1.
    :param accepted_major: Eligible ADD Activity/Skill/Artifact changes. Example: 1.
    :param accepted_minor: Other eligible accepted changes. Example: 1.
    :param points_to_create: Karma not yet stored. Example: 5000.
    :param points_present: Karma already stored for these events. Example: 0.
    :param specs: Idempotent award inputs. Example: (first_release_spec,).
    """

    username: str
    user_id: int
    released_playbooks: int
    accepted_major: int
    accepted_minor: int
    points_to_create: int
    points_present: int
    specs: tuple[AwardSpec, ...]


class Command(BaseCommand):
    """Replay first-release and accepted-change karma for named contributors."""

    help = (
        "Dry-run first-release and accepted-change karma for named users. "
        "Pass --apply to write. Pass --summaries to store a contribution paragraph."
    )

    def add_arguments(self, parser) -> None:
        """Declare the operator flags. Dry-run stays the default.

        :param parser: Django argument parser. Example: management parser.
        :return: None. Example: None.
        """
        parser.add_argument(
            "--usernames",
            required=True,
            help="Comma-separated usernames. Example: nora,maria",
        )
        parser.add_argument(
            "--apply",
            action="store_true",
            help="Write karma awards and expert profiles. Omit for a dry-run.",
        )
        parser.add_argument(
            "--summaries",
            action="store_true",
            help="Generate contribution summaries when a provider port is configured.",
        )

    def handle(self, *args, **options) -> None:
        """Plan or write expert rows for the named accounts only.

        :param args: Unused positional arguments. Example: ().
        :param options: Parsed flags. Example: {"usernames": "nora", "apply": False}.
        :return: None. Example: None after one dry-run line.
        :raises CommandError: For the seed database, a missing summary port, or missing tables.
        """
        apply = bool(options["apply"])
        summaries = bool(options["summaries"])
        _refuse_seed_database()
        usernames = _parse_usernames(options["usernames"])
        service = _require_summary_service() if summaries else None
        users = _load_users(usernames)
        tables_ready = _award_tables_exist()
        if apply and not tables_ready:
            raise CommandError(
                "Karma and expert profile tables must already exist. Refusing to migrate."
            )
        if apply:
            for user in users:
                _correlation_id(user.get_username())
        plans = tuple(_plan_user(user, tables_ready=tables_ready) for user in users)
        self._report(plans, apply=apply, summaries=summaries)
        if apply:
            self._apply_plans(plans, summaries=summaries, service=service)

    def _report(
        self, plans: tuple[_BackfillPlan, ...], *, apply: bool, summaries: bool
    ) -> None:
        """Print one operator line per user and log the decision.

        :param plans: Named-user plans. Example: (nora_plan,).
        :param apply: Whether this run will write. Example: False.
        :param summaries: Whether a paragraph would be generated. Example: False.
        :return: None. Example: None.
        """
        mode = "apply" if apply else "dry-run"
        logger.info(
            "%s | config | mode=%s summaries=%s user_count=%s",
            _COMMAND,
            mode,
            "on" if summaries else "off",
            len(plans),
        )
        for plan in plans:
            self.stdout.write(_format_plan(plan, summaries=summaries))
            logger.info(
                "%s | processing | user_id=%s released_playbooks=%s "
                "accepted_major=%s accepted_minor=%s points_to_create=%s "
                "points_present=%s summary=%s mode=%s",
                _COMMAND,
                plan.user_id,
                plan.released_playbooks,
                plan.accepted_major,
                plan.accepted_minor,
                plan.points_to_create,
                plan.points_present,
                "yes" if summaries else "no",
                mode,
            )

    def _apply_plans(
        self,
        plans: tuple[_BackfillPlan, ...],
        *,
        summaries: bool,
        service: ContributionSummaryService | None,
    ) -> None:
        """Persist awards and profiles for each planned user.

        :param plans: Named-user plans. Example: (nora_plan,).
        :param summaries: Whether to call the summary port. Example: False.
        :param service: Configured summary orchestrator. Example: None.
        :return: None. Example: None after one profile write.
        """
        for plan in plans:
            _apply_plan(plan, summaries=summaries, service=service)


def _refuse_seed_database() -> None:
    """Stop when Django is pointed at the tracked repo seed.

    :return: None. Example: None for a test database.
    :raises CommandError: When the database file name is mimir.db or mimir.dev.db.
    """
    name = settings.DATABASES["default"].get("NAME", "")
    if Path(str(name)).name in _SEED_DATABASES:
        raise CommandError(
            "Refusing to run against the repo seed database mimir.db or mimir.dev.db. "
            "Pass the target with DATABASE_URL."
        )


def _parse_usernames(raw: str) -> tuple[str, ...]:
    """Split the operator list without scanning the user table.

    :param raw: Comma-separated names. Example: "nora,maria".
    :return: Unique names in order. Example: ("nora", "maria").
    :raises CommandError: When the list is empty or contains a blank token.
    """
    if not isinstance(raw, str) or not raw.strip():
        raise CommandError("Pass --usernames with at least one username.")
    names: list[str] = []
    for token in raw.split(","):
        username = token.strip()
        if not username:
            raise CommandError("Pass --usernames without blank names.")
        if username not in names:
            names.append(username)
    return tuple(names)


def _require_summary_service() -> ContributionSummaryService:
    """Resolve the override port, else Anthropic only when Galdr Anthropic is on.

    :return: Real summary orchestrator. Example: service bound to ScriptedLLM.
    :raises CommandError: When neither override nor Anthropic is available.
    """
    try:
        port = resolve_processing_llm()
    except ValueError as error:
        raise CommandError(str(error)) from error
    if port is not None:
        logger.info("%s | config | summary_port=override", _COMMAND)
        return build_contribution_summary_service(port)
    if settings.GALDR_USE_ANTHROPIC:
        logger.info("%s | config | summary_port=anthropic", _COMMAND)
        return build_contribution_summary_service()
    raise CommandError(_MISSING_SUMMARY_PORT)


def _load_users(usernames: tuple[str, ...]) -> tuple[object, ...]:
    """Load only the named accounts.

    :param usernames: Operator names. Example: ("nora",).
    :return: User rows in the requested order. Example: (nora_user,).
    :raises CommandError: When a named account does not exist.
    """
    user_model = get_user_model()
    found = user_model.objects.filter(username__in=usernames)
    by_name = {user.get_username(): user for user in found}
    missing = [name for name in usernames if name not in by_name]
    if missing:
        raise CommandError("Unknown username. Pass an existing account.")
    return tuple(by_name[name] for name in usernames)


def _award_tables_exist() -> bool:
    """Report whether karma and expert-profile tables are already migrated.

    :return: True when both tables exist. Example: True.
    """
    existing = set(connection.introspection.table_names())
    required = {KarmaAward._meta.db_table, ExpertProfile._meta.db_table}
    ready = required <= existing
    logger.info("%s | validation | karma_tables_ready=%s", _COMMAND, str(ready).lower())
    return ready


def _correlation_id(username: str) -> str:
    """Build the safe backfill correlation ID for one username.

    :param username: Account name. Example: "nora".
    :return: Correlation ID. Example: "backfill-nora".
    :raises CommandError: When the name cannot form a safe correlation ID.
    """
    correlation_id = f"backfill-{username}"
    if _CORRELATION_ID.fullmatch(correlation_id) and AWARD_CORRELATION_ID.fullmatch(
        correlation_id
    ):
        return correlation_id
    raise CommandError("Username cannot form a safe backfill correlation ID.")


def _plan_user(user, *, tables_ready: bool) -> _BackfillPlan:
    """Count released books, accepted changes, and karma still to write.

    :param user: Named account. Example: nora.
    :param tables_ready: Whether award rows can be read. Example: True.
    :return: Dry-run plan. Example: plan with points_to_create=5000.
    """
    specs = _release_specs(user) + _accepted_specs(user)
    to_create, present = _split_points(user.pk, specs, tables_ready=tables_ready)
    return _BackfillPlan(
        username=user.get_username(),
        user_id=user.pk,
        released_playbooks=Playbook.objects.filter(
            author_id=user.pk, status="released"
        ).count(),
        accepted_major=sum(spec.source_kind == "major" for spec in specs),
        accepted_minor=sum(spec.source_kind == "minor" for spec in specs),
        points_to_create=to_create,
        points_present=present,
        specs=specs,
    )


def _release_specs(user) -> tuple[AwardSpec, ...]:
    """Build first-release specs from live receipts, then retrospective gaps.

    Live v1.0 RELEASE receipts win when eligible. Released books that never
    received a first-release award get one retrospective award snapshotting
    the playbook's current category.

    :param user: Playbook author. Example: nora.
    :return: Eligible 5000-point specs. Example: (product_release_spec,).
    """
    receipts = PlaybookVersion.objects.filter(
        playbook__author_id=user.pk,
        playbook__status="released",
        version_number=FIRST_RELEASE_VERSION,
        source=VersionSource.RELEASE,
        is_major=True,
    ).select_related("playbook")
    receipt_specs = tuple(
        spec
        for receipt in receipts
        if (spec := _eligible_release_spec(user, receipt)) is not None
    )
    covered = {
        spec.playbook_id_snapshot
        for spec in receipt_specs
        if spec.playbook_id_snapshot is not None
    }
    retrospective = _retrospective_release_specs(user, covered_playbook_ids=covered)
    return receipt_specs + retrospective


def _retrospective_release_specs(
    user, *, covered_playbook_ids: set[int]
) -> tuple[AwardSpec, ...]:
    """Award released books that lack a first-release row or receipt plan.

    Snapshot the playbook's current category. Skip unrecognized categories and
    books already planned from a live receipt. Idempotent via first_release
    event identity and the unique playbook release constraint.

    :param user: Author being replayed. Example: nora.
    :param covered_playbook_ids: Playbook IDs already planned from receipts.
        Example: {6302}.
    :return: Retrospective 5000-point specs. Example: (design_release_spec,).
    """
    released = Playbook.objects.filter(author_id=user.pk, status="released").order_by(
        "pk"
    )
    awarded_ids = set(
        KarmaAward.objects.filter(
            recipient_id=user.pk,
            source_kind=KarmaAward.SourceKind.RELEASE,
            playbook_id_snapshot__isnull=False,
        ).values_list("playbook_id_snapshot", flat=True)
    )
    receipt_owned_ids = set(
        PlaybookVersion.objects.filter(
            playbook__author_id=user.pk,
            playbook__status="released",
            version_number=FIRST_RELEASE_VERSION,
            source=VersionSource.RELEASE,
            is_major=True,
        ).values_list("playbook_id", flat=True)
    )
    specs: list[AwardSpec] = []
    for playbook in released:
        if playbook.pk in covered_playbook_ids:
            continue
        if playbook.pk in receipt_owned_ids:
            _log_release_skip(user.pk, playbook.pk, "receipt_ineligible_no_fallback")
            continue
        if playbook.pk in awarded_ids:
            existing = _existing_release_specification(user.pk, playbook.pk)
            if existing is not None:
                specs.append(existing)
            continue
        if playbook.category not in CATEGORY_SLUGS:
            _log_release_skip(user.pk, playbook.pk, "unrecognized_category")
            continue
        specs.append(_retrospective_release_specification(playbook))
        logger.info(
            "%s | branch | user_id=%s playbook_id=%s reason=retrospective_current_category "
            "category=%s",
            _COMMAND,
            user.pk,
            playbook.pk,
            playbook.category,
        )
    return tuple(specs)


def _existing_release_specification(
    user_id: int, playbook_id: int
) -> AwardSpec | None:
    """Rebuild a stored first-release award for idempotent dry-run accounting.

    :param user_id: Recipient ID. Example: 42.
    :param playbook_id: Playbook snapshot ID. Example: 50.
    :return: Matching AwardSpec, or None if the row is missing. Example: release spec.
    """
    row = KarmaAward.objects.filter(
        recipient_id=user_id,
        source_kind=KarmaAward.SourceKind.RELEASE,
        playbook_id_snapshot=playbook_id,
    ).first()
    if row is None:
        return None
    return AwardSpec(
        recipient_id=row.recipient_id,
        source_kind="release",
        points=row.points,
        category=row.category,
        event_identity=row.event_identity,
        playbook_id_snapshot=row.playbook_id_snapshot,
        change_id_snapshot=row.change_id_snapshot,
        occurred_at=row.occurred_at,
        event_channel=row.event_channel,
        entity_type_snapshot=row.entity_type_snapshot,
        entity_id_snapshot=row.entity_id_snapshot,
    )


def _retrospective_release_specification(playbook: Playbook) -> AwardSpec:
    """Build a first-release award from the playbook's current category.

    :param playbook: Released playbook with a recognized category. Example: pk=50.
    :return: Immutable 5000-point release award. Example: data_science release.
    """
    occurred_at = (
        PlaybookVersion.objects.filter(playbook_id=playbook.pk)
        .order_by("created_at")
        .values_list("created_at", flat=True)
        .first()
    )
    if occurred_at is None:
        occurred_at = playbook.created_at if playbook.created_at else timezone.now()
    return AwardSpec(
        recipient_id=playbook.author_id,
        source_kind="release",
        points=FIRST_RELEASE_POINTS,
        category=playbook.category,
        event_identity=KarmaService.first_release_identity(playbook.pk),
        playbook_id_snapshot=playbook.pk,
        change_id_snapshot=None,
        occurred_at=occurred_at,
        event_channel=EventChannel.RELEASE,
        entity_type_snapshot=None,
        entity_id_snapshot=None,
    )


def _eligible_release_spec(user, receipt: PlaybookVersion) -> AwardSpec | None:
    """Return one first-release spec, or None when the receipt is ineligible.

    :param user: Author being replayed. Example: nora.
    :param receipt: Candidate v1.0 release row. Example: PlaybookVersion(pk=9).
    :return: Award spec or None. Example: None for a blank category.
    """
    playbook = receipt.playbook
    try:
        eligible = KarmaService._validate_release_receipt(playbook, receipt, user)
    except ValidationError, PermissionError:
        _log_release_skip(user.pk, playbook.pk, "ineligible_receipt")
        return None
    if not eligible:
        _log_release_skip(user.pk, playbook.pk, "not_first_release")
        return None
    try:
        return KarmaService._first_release_specification(playbook, receipt)
    except ValidationError:
        _log_release_skip(user.pk, playbook.pk, "unrecognized_category")
        return None


def _log_release_skip(user_id: int, playbook_id: int, reason: str) -> None:
    """Log a first-release skip without inventing a category.

    :param user_id: Author ID. Example: 42.
    :param playbook_id: Skipped playbook ID. Example: 6302.
    :param reason: Stable skip reason. Example: "unrecognized_category".
    :return: None. Example: None.
    """
    logger.info(
        "%s | branch | user_id=%s playbook_id=%s reason=%s",
        _COMMAND,
        user_id,
        playbook_id,
        reason,
    )


def _accepted_specs(user) -> tuple[AwardSpec, ...]:
    """Build accepted-change specs from current and legacy publications.

    :param user: PIP creator. Example: nora.
    :return: Major and minor specs. Example: (add_activity_spec, alter_spec).
    """
    pips = ProcessImprovementProposal.objects.filter(
        created_by_id=user.pk, status__in=_ACCEPTED_STATUSES
    ).select_related("playbook")
    specs: list[AwardSpec] = []
    for pip in pips:
        specs.extend(_accepted_specs_for_pip(user.pk, pip))
    return tuple(specs)


def _accepted_specs_for_pip(
    user_id: int, pip: ProcessImprovementProposal
) -> tuple[AwardSpec, ...]:
    """Read one proposal's award specs without inserting rows.

    :param user_id: Submitter ID. Example: 42.
    :param pip: Accepted proposal. Example: PIP 81.
    :return: Specs the backfill would persist. Example: ().
    :raises CommandError: If existing awards conflict with the publication.
    """
    trace = f"user_id={user_id} pip_id={pip.pk}"
    try:
        with transaction.atomic():
            pip = KarmaService._load_awardable_accepted_pip(pip)
            return KarmaService._accepted_change_specs(pip, trace=trace, backfill=True)
    except ValidationError as error:
        raise CommandError(
            f"Conflicting accepted-change awards for PIP {pip.pk}."
        ) from error


def _split_points(
    user_id: int, specs: tuple[AwardSpec, ...], *, tables_ready: bool
) -> tuple[int, int]:
    """Separate points that still need a row from points already stored.

    :param user_id: Recipient ID. Example: 42.
    :param specs: Candidate awards. Example: (release_spec,).
    :param tables_ready: Whether KarmaAward can be queried. Example: True.
    :return: Points to create and points already present. Example: (5000, 0).
    """
    if not specs:
        return 0, 0
    if not tables_ready:
        return sum(spec.points for spec in specs), 0
    present_ids = set(
        KarmaAward.objects.filter(
            recipient_id=user_id,
            event_identity__in=[spec.event_identity for spec in specs],
        ).values_list("event_identity", flat=True)
    )
    to_create = sum(
        spec.points for spec in specs if spec.event_identity not in present_ids
    )
    present = sum(spec.points for spec in specs if spec.event_identity in present_ids)
    return to_create, present


def _format_plan(plan: _BackfillPlan, *, summaries: bool) -> str:
    """Render the one dry-run line for an operator.

    :param plan: User plan. Example: nora with 5000 points to create.
    :param summaries: Whether this run would generate a paragraph. Example: False.
    :return: Single line. Example: "nora released_playbooks=1 ... summary=no".
    """
    summary = "yes" if summaries else "no"
    return (
        f"{plan.username} released_playbooks={plan.released_playbooks} "
        f"accepted_major={plan.accepted_major} accepted_minor={plan.accepted_minor} "
        f"points_to_create={plan.points_to_create} points_present={plan.points_present} "
        f"summary={summary}"
    )


def _apply_plan(
    plan: _BackfillPlan,
    *,
    summaries: bool,
    service: ContributionSummaryService | None,
) -> None:
    """Write this user's awards and profile, then an optional summary.

    :param plan: User plan. Example: nora_plan.
    :param summaries: Whether to generate a paragraph. Example: False.
    :param service: Summary orchestrator when summaries are on. Example: None.
    :return: None. Example: None.
    """
    correlation_id = _correlation_id(plan.username)
    logger.info(
        "%s | domain_write | user_id=%s award_count=%s correlation_id=%s",
        _COMMAND,
        plan.user_id,
        len(plan.specs),
        correlation_id,
    )
    with transaction.atomic():
        if plan.specs:
            KarmaService.persist_awards(plan.specs, correlation_id=correlation_id)
        _ensure_profile(plan.user_id)
    if summaries and service is not None:
        _write_summary(service, plan.user_id, correlation_id)


def _ensure_profile(user_id: int) -> None:
    """Create an empty expert profile when the account does not have one.

    :param user_id: Account ID. Example: 42.
    :return: None. Example: None after get_or_create.
    """
    _profile, created = ExpertProfile.objects.get_or_create(user_id=user_id)
    logger.info(
        "%s | domain_write | user_id=%s profile_created=%s",
        _COMMAND,
        user_id,
        str(created).lower(),
    )


def _write_summary(
    service: ContributionSummaryService, user_id: int, correlation_id: str
) -> None:
    """Store a summary or failure status and continue after a provider failure.

    :param service: Configured orchestrator. Example: ScriptedLLM service.
    :param user_id: Account ID. Example: 42.
    :param correlation_id: Safe run ID. Example: "backfill-nora".
    :return: None. Example: None after a success or recorded failure.
    """
    try:
        result = service.refresh_for_subject(user_id, correlation_id)
    except (DatabaseError, ValidationError, ValueError) as error:
        logger.error(
            "%s | error | user_id=%s reason=summary_failed error_type=%s",
            _COMMAND,
            user_id,
            type(error).__name__,
        )
        return
    logger.info(
        "%s | exit | user_id=%s summary_outcome=%s summary_updated=%s karma_awarded=0",
        _COMMAND,
        user_id,
        result.outcome,
        str(result.summary_updated).lower(),
    )
