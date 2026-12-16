"""Apply accepted :class:`~methodology.models.PipChange` rows to playbook data."""

from __future__ import annotations

import logging
from decimal import Decimal
from typing import TYPE_CHECKING

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Max

from methodology.models import (
    Activity,
    Agent,
    Artifact,
    ArtifactInput,
    Phase,
    PipChange,
    PlaybookVersion,
    Rule,
    Skill,
    VersionSource,
    Workflow,
)
from methodology.services.activity_service import ActivityService
from methodology.services.artifact_service import ArtifactService
from methodology.services.pip_link_service import (
    link_change_summary_label,
    normalize_internal_ref,
    relationship_exists,
    resolve_entity_ref,
)
from methodology.services.workflow_service import WorkflowService

if TYPE_CHECKING:
    from django.contrib.auth.models import AbstractBaseUser

    from methodology.models import Playbook, ProcessImprovementProposal

logger = logging.getLogger(__name__)

_VALID_ARTIFACT_TYPES = {choice[0] for choice in Artifact.ARTIFACT_TYPES}

_APPEND_PREFIX = "APPEND TO GUIDANCE:"


def _normalize_artifact_type(raw: str | None) -> str:
    """Return a valid Artifact.ARTIFACT_TYPES value, falling back to 'Other'.

    Prevents PIP acceptance from failing when a change carries an artifact
    type that is not in the current vocabulary (e.g. 'Reference Architecture'
    before it was added to ARTIFACT_TYPES).
    """
    candidate = (raw or "").strip()
    if not candidate:
        return "Document"
    if candidate in _VALID_ARTIFACT_TYPES:
        return candidate
    logger.warning(
        "PIP apply: unrecognized artifact type %r — falling back to 'Other'", candidate
    )
    return "Other"


class PipApplyChangesService:
    """Routes typed deltas to playbook mutations."""

    @staticmethod
    def apply_changes(
        *,
        pip: ProcessImprovementProposal,
        accepted: list[PipChange],
        playbook: Playbook,
    ) -> dict[str, tuple[str, int]]:
        """
        Apply accepted changes to the playbook in stable order.

        :param pip: Parent proposal (audit context).
        :param accepted: Ordered list accepted by administrators.
        :param playbook: Target released playbook row.
        :return: ``internal_ref`` → ``(entity_type, pk)`` map built during apply.
        :raises ValidationError: if a change cannot be applied safely.
        """
        ref_map: dict[str, tuple[str, int]] = {}
        for change in sorted(accepted, key=lambda c: (c.order, c.pk)):
            PipApplyChangesService._apply_single_change(
                pip=pip,
                playbook=playbook,
                change=change,
                ref_map=ref_map,
            )
        return ref_map

    @staticmethod
    def _apply_single_change(
        *,
        pip: ProcessImprovementProposal,
        playbook: Playbook,
        change: PipChange,
        ref_map: dict[str, tuple[str, int]],
    ) -> None:
        ct = change.change_type
        et = change.entity_type
        if ct == PipChange.CHANGE_ADD:
            created_pk = PipApplyChangesService._apply_add(
                playbook=playbook,
                change=change,
                pip_pk=pip.pk,
                ref_map=ref_map,
            )
            if change.internal_ref and created_pk is not None:
                key = normalize_internal_ref(change.internal_ref)
                ref_map[key] = (change.entity_type, created_pk)
                logger.info(
                    "PIP apply registered internal_ref %s → %s pk=%s",
                    key,
                    change.entity_type,
                    created_pk,
                )
            return
        if ct == PipChange.CHANGE_ALTER:
            PipApplyChangesService._apply_alter(
                playbook=playbook,
                entity_type=et,
                change=change,
                pip_pk=pip.pk,
                ref_map=ref_map,
            )
            return
        if ct == PipChange.CHANGE_DROP:
            PipApplyChangesService._apply_drop(
                playbook=playbook,
                entity_type=et,
                change=change,
                pip_pk=pip.pk,
            )
            return
        if ct in {PipChange.CHANGE_LINK, PipChange.CHANGE_UNLINK}:
            PipApplyChangesService._apply_link_or_unlink(
                playbook=playbook,
                change=change,
                ref_map=ref_map,
                pip_pk=pip.pk,
            )
            return
        raise ValidationError(f"Unknown change_type {ct}.")

    @staticmethod
    def _resolve_parent_workflow_id(
        *,
        change: PipChange,
        playbook: Playbook,
        ref_map: dict[str, tuple[str, int]],
    ) -> int:
        if change.parent_workflow_ref:
            return resolve_entity_ref(
                ref=change.parent_workflow_ref,
                expected_type=PipChange.ENTITY_WORKFLOW,
                playbook_id=playbook.pk,
                ref_map=ref_map,
            )
        if change.parent_workflow_id:
            return change.parent_workflow_id
        raise ValidationError(
            "ADD Activity requires parent_workflow in target playbook."
        )

    @staticmethod
    def _resolve_insert_after_activity_id(
        *,
        change: PipChange,
        playbook: Playbook,
        ref_map: dict[str, tuple[str, int]],
    ) -> int | None:
        if change.insert_after_activity_ref:
            return resolve_entity_ref(
                ref=change.insert_after_activity_ref,
                expected_type=PipChange.ENTITY_ACTIVITY,
                playbook_id=playbook.pk,
                ref_map=ref_map,
            )
        if change.insert_after_activity_id:
            return change.insert_after_activity_id
        return None

    @staticmethod
    def _resolve_phase_id(
        *,
        change: PipChange,
        playbook: Playbook,
        ref_map: dict[str, tuple[str, int]],
    ) -> int | None:
        if not change.phase_ref:
            return None
        return resolve_entity_ref(
            ref=change.phase_ref,
            expected_type=PipChange.ENTITY_PHASE,
            playbook_id=playbook.pk,
            ref_map=ref_map,
        )

    @staticmethod
    def _apply_add(
        *,
        playbook: Playbook,
        change: PipChange,
        pip_pk: int,
        ref_map: dict[str, tuple[str, int]],
    ) -> int | None:
        et = change.entity_type
        if et == PipChange.ENTITY_ACTIVITY:
            parent_id = PipApplyChangesService._resolve_parent_workflow_id(
                change=change,
                playbook=playbook,
                ref_map=ref_map,
            )
            parent = Workflow.objects.get(pk=parent_id, playbook_id=playbook.pk)
            name = change.name.strip()
            if not name:
                raise ValidationError("ADD Activity requires a name.")
            guidance_body = (
                change.content.strip()
                if change.content and change.content.strip()
                else "## TBD"
            )
            after_id = PipApplyChangesService._resolve_insert_after_activity_id(
                change=change,
                playbook=playbook,
                ref_map=ref_map,
            )
            phase_id = PipApplyChangesService._resolve_phase_id(
                change=change,
                playbook=playbook,
                ref_map=ref_map,
            )
            if change.append_to_playbook_end or after_id is None:
                agg = Activity.objects.filter(workflow_id=parent.pk).aggregate(
                    m=Max("order"),
                )
                next_order = int(agg["m"] or 0) + 1
            else:
                after = Activity.objects.get(pk=after_id)
                if after.workflow_id != parent.pk:
                    raise ValidationError("Insert-after activity mismatch.")
                _bump_orders_after_activity(after.workflow_id, after.order)
                next_order = after.order + 1
            act = Activity.objects.create(
                workflow=parent,
                name=name[:200],
                guidance=guidance_body,
                order=next_order,
                phase_id=phase_id,
            )
            logger.info(
                "PIP apply ADD Activity pk=%s pip=%s workflow=%s order=%s phase=%s",
                act.pk,
                pip_pk,
                parent.pk,
                next_order,
                phase_id,
            )
            return act.pk

        if et == PipChange.ENTITY_PHASE:
            name = change.name.strip()
            if not name:
                raise ValidationError("ADD Phase requires a name.")
            agg = Phase.objects.filter(playbook_id=playbook.pk).aggregate(
                m=Max("order")
            )
            next_order = int(agg["m"] or 0) + 1
            ph = Phase.objects.create(
                playbook=playbook,
                name=name[:200],
                description=(change.content or "")[:500],
                order=next_order,
            )
            logger.info(
                "PIP apply ADD Phase pk=%s pip=%s order=%s", ph.pk, pip_pk, next_order
            )
            return ph.pk

        if et == PipChange.ENTITY_WORKFLOW:
            name = change.name.strip()
            if not name:
                raise ValidationError("ADD Workflow requires a name.")
            agg = Workflow.objects.filter(playbook_id=playbook.pk).aggregate(
                m=Max("order")
            )
            next_order = int(agg["m"] or 0) + 1
            wf, created = Workflow.objects.get_or_create(
                playbook=playbook,
                name=name[:100],
                defaults={
                    "description": (change.content or "")[:500],
                    "order": next_order,
                    "abbreviation": "",
                },
            )
            if not created:
                logger.info("PIP ADD Workflow name conflict pip=%s change=%s", pip_pk, change.pk)
                raise ValidationError(
                    f"Workflow '{wf.name}' already exists in this playbook. "
                    "Choose a different name or edit the existing workflow."
                )
            logger.info(
                "PIP apply ADD Workflow pk=%s pip=%s order=%s",
                wf.pk,
                pip_pk,
                next_order,
            )
            return wf.pk

        if et == PipChange.ENTITY_SKILL:
            title = change.name.strip()
            if not title:
                raise ValidationError("ADD Skill requires a name/title.")
            sk = Skill.objects.create(
                playbook=playbook,
                title=title[:200],
                content=change.content.strip(),
            )
            logger.info("PIP apply ADD Skill pk=%s pip=%s", sk.pk, pip_pk)
            return sk.pk

        if et == PipChange.ENTITY_AGENT:
            name = change.name.strip()
            if not name:
                raise ValidationError("ADD Agent requires a name.")
            ag = Agent.objects.create(
                playbook=playbook,
                name=name[:200],
                description=change.content.strip(),
            )
            logger.info("PIP apply ADD Agent pk=%s pip=%s", ag.pk, pip_pk)
            return ag.pk

        if et == PipChange.ENTITY_RULE:
            title = change.name.strip()
            if not title:
                raise ValidationError("ADD Rule requires a name/title.")
            from django.utils.text import slugify

            base_slug = slugify(title)[:200] or "rule"
            slug = base_slug
            n = 1
            while Rule.objects.filter(playbook=playbook, slug=slug).exists():
                slug = f"{base_slug}-{n}"[:220]
                n += 1
            ru = Rule.objects.create(
                playbook=playbook,
                title=title[:200],
                slug=slug,
                content=change.content.strip(),
            )
            logger.info("PIP apply ADD Rule pk=%s pip=%s", ru.pk, pip_pk)
            return ru.pk

        if et == PipChange.ENTITY_ARTIFACT:
            if not change.produced_by_activity_ref:
                raise ValidationError("ADD Artifact requires produced_by_activity_ref.")
            producer_id = resolve_entity_ref(
                ref=change.produced_by_activity_ref,
                expected_type=PipChange.ENTITY_ACTIVITY,
                playbook_id=playbook.pk,
                ref_map=ref_map,
            )
            producer = Activity.objects.select_related("workflow").get(pk=producer_id)
            if producer.workflow.playbook_id != playbook.pk:
                raise ValidationError("Producer activity playbook mismatch.")
            name = change.name.strip()
            if not name:
                raise ValidationError("ADD Artifact requires a name.")
            art = ArtifactService.create_artifact(
                playbook=playbook,
                produced_by=producer,
                name=name[:200],
                description=(change.content or "").strip(),
                type=_normalize_artifact_type(change.artifact_type),
                is_required=bool(change.artifact_is_required),
            )
            logger.info(
                "PIP apply ADD Artifact pk=%s pip=%s producer=%s",
                art.pk,
                pip_pk,
                producer_id,
            )
            return art.pk
        raise ValidationError(f"Unsupported ADD entity '{et}'.")

    @staticmethod
    def _apply_link_or_unlink(
        *,
        playbook: Playbook,
        change: PipChange,
        ref_map: dict[str, tuple[str, int]],
        pip_pk: int,
    ) -> None:
        rel = change.relationship_type
        src_id = resolve_entity_ref(
            ref=change.source_entity_ref,
            expected_type=change.source_entity_type,
            playbook_id=playbook.pk,
            ref_map=ref_map,
        )
        tgt_id = resolve_entity_ref(
            ref=change.target_entity_ref,
            expected_type=change.target_entity_type,
            playbook_id=playbook.pk,
            ref_map=ref_map,
        )
        is_link = change.change_type == PipChange.CHANGE_LINK
        exists = relationship_exists(
            relationship_type=rel,
            source_id=src_id,
            target_id=tgt_id,
        )
        if is_link and exists:
            logger.info(
                "PIP apply LINK skipped duplicate %s pip=%s",
                link_change_summary_label(change),
                pip_pk,
            )
            return
        if not is_link and not exists:
            raise ValidationError(
                f"UNLINK target relationship missing: {link_change_summary_label(change)}"
            )

        if rel == PipChange.REL_SKILL_ACTIVITY:
            if is_link:
                ActivityService.add_activity_skill(tgt_id, src_id)
            else:
                ActivityService.remove_activity_skill(tgt_id, src_id)
        elif rel == PipChange.REL_RULE_ACTIVITY:
            if is_link:
                ActivityService.add_activity_rule(tgt_id, src_id)
            else:
                ActivityService.remove_activity_rule(tgt_id, src_id)
        elif rel == PipChange.REL_AGENT_ACTIVITY:
            if is_link:
                ActivityService.set_activity_agent(tgt_id, src_id)
            else:
                ActivityService.clear_activity_agent(tgt_id)
        elif rel == PipChange.REL_ACTIVITY_WORKFLOW:
            if is_link:
                WorkflowService.add_activity_to_workflow(
                    src_id, tgt_id, order=change.order
                )
            else:
                WorkflowService.remove_activity_from_workflow(src_id, tgt_id)
        elif rel == PipChange.REL_ARTIFACT_ACTIVITY:
            if is_link:
                ArtifactInput.objects.get_or_create(
                    artifact_id=src_id,
                    activity_id=tgt_id,
                    defaults={"is_required": True},
                )
            else:
                ArtifactInput.objects.filter(
                    artifact_id=src_id,
                    activity_id=tgt_id,
                ).delete()
        elif rel == PipChange.REL_ACTIVITY_PREDECESSOR:
            successor = Activity.objects.select_related("workflow").get(pk=tgt_id)
            if is_link:
                predecessor = Activity.objects.get(pk=src_id)
                ActivityService.set_predecessor(successor, predecessor)
            else:
                ActivityService.clear_predecessor(successor)
        else:
            raise ValidationError(f"Unsupported relationship_type '{rel}'.")

        logger.info(
            "PIP apply %s %s pip=%s src=%s tgt=%s",
            change.change_type,
            rel,
            pip_pk,
            src_id,
            tgt_id,
        )

    @staticmethod
    def _apply_alter(
        *,
        playbook: Playbook,
        entity_type: str,
        change: PipChange,
        pip_pk: int,
        ref_map: dict[str, tuple[str, int]],
    ) -> None:
        cid = change.target_id
        if cid is None:
            raise ValidationError("ALTER requires target_id.")

        body = change.content.strip() if change.content else ""

        if entity_type == PipChange.ENTITY_ACTIVITY:
            act = Activity.objects.select_related("workflow").get(pk=cid)
            if act.workflow.playbook_id != playbook.pk:
                raise ValidationError("Activity not in playbook.")
            if body:
                if body.startswith(_APPEND_PREFIX):
                    suffix = body[len(_APPEND_PREFIX) :].strip()
                    act.guidance = (act.guidance or "").rstrip() + "\n\n" + suffix
                else:
                    act.guidance = body
            if change.name.strip():
                act.name = change.name.strip()[:200]
            if change.phase_ref:
                act.phase_id = PipApplyChangesService._resolve_phase_id(
                    change=change,
                    playbook=playbook,
                    ref_map=ref_map,
                )
            act.save(update_fields=["guidance", "name", "phase_id", "updated_at"])
            if change.display_order is not None:
                old_order = act.order
                ActivityService.set_activity_order(act, int(change.display_order))
                act.refresh_from_db()
                logger.info(
                    "PIP apply ALTER Activity pk=%s pip=%s display_order %s→%s",
                    cid,
                    pip_pk,
                    old_order,
                    act.order,
                )
            logger.info("PIP apply ALTER Activity pk=%s pip=%s", cid, pip_pk)
            return

        if entity_type == PipChange.ENTITY_WORKFLOW:
            wf = Workflow.objects.get(pk=cid)
            if wf.playbook_id != playbook.pk:
                raise ValidationError("Workflow playbook mismatch.")
            if change.name.strip():
                wf.name = change.name.strip()[:100]
            wf.description = (body or wf.description or "")[:500]
            wf.save(update_fields=["name", "description", "updated_at"])
            if change.display_order is not None:
                _set_workflow_order(wf, change.display_order, pip_pk)
            logger.info("PIP apply ALTER Workflow pk=%s pip=%s", cid, pip_pk)
            return

        if entity_type == PipChange.ENTITY_PHASE:
            ph = Phase.objects.get(pk=cid)
            if ph.playbook_id != playbook.pk:
                raise ValidationError("Phase playbook mismatch.")
            if change.name.strip():
                ph.name = change.name.strip()[:200]
            if body:
                ph.description = body[:500]
            ph.save(update_fields=["name", "description", "updated_at"])
            logger.info("PIP apply ALTER Phase pk=%s pip=%s", cid, pip_pk)
            return

        if entity_type == PipChange.ENTITY_SKILL:
            sk = Skill.objects.get(pk=cid)
            if sk.playbook_id != playbook.pk:
                raise ValidationError("Skill playbook mismatch.")
            if change.name.strip():
                sk.title = change.name.strip()[:200]
            if body:
                if body.startswith(_APPEND_PREFIX):
                    suffix = body[len(_APPEND_PREFIX) :].strip()
                    sk.content = (sk.content or "").rstrip() + "\n\n" + suffix
                else:
                    sk.content = body
            sk.save(update_fields=["title", "content", "updated_at"])
            logger.info("PIP apply ALTER Skill pk=%s pip=%s", cid, pip_pk)
            return

        if entity_type == PipChange.ENTITY_AGENT:
            ag = Agent.objects.get(pk=cid)
            if ag.playbook_id != playbook.pk:
                raise ValidationError("Agent playbook mismatch.")
            if body:
                ag.description = body
            if change.name.strip():
                ag.name = change.name.strip()[:200]
            ag.save(update_fields=["description", "name", "updated_at"])
            logger.info("PIP apply ALTER Agent pk=%s pip=%s", cid, pip_pk)
            return

        if entity_type == PipChange.ENTITY_ARTIFACT:
            art = Artifact.objects.get(pk=cid)
            if art.playbook_id != playbook.pk:
                raise ValidationError("Artifact playbook mismatch.")
            if change.name.strip():
                art.name = change.name.strip()[:200]
            if body:
                art.description = body
            if change.artifact_type.strip():
                art.type = change.artifact_type.strip()[:50]
            art.is_required = bool(change.artifact_is_required)
            art.save(
                update_fields=[
                    "name",
                    "description",
                    "type",
                    "is_required",
                    "updated_at",
                ]
            )
            logger.info("PIP apply ALTER Artifact pk=%s pip=%s", cid, pip_pk)
            return

        if entity_type == PipChange.ENTITY_RULE:
            ru = Rule.objects.get(pk=cid)
            if ru.playbook_id != playbook.pk:
                raise ValidationError("Rule playbook mismatch.")
            if change.name.strip():
                ru.title = change.name.strip()[:200]
            if body:
                if body.startswith(_APPEND_PREFIX):
                    suffix = body[len(_APPEND_PREFIX) :].strip()
                    ru.content = (ru.content or "").rstrip() + "\n\n" + suffix
                else:
                    ru.content = body
            ru.save(update_fields=["title", "content", "updated_at"])
            logger.info("PIP apply ALTER Rule pk=%s pip=%s", cid, pip_pk)
            return

        raise ValidationError(f"Unsupported ALTER entity '{entity_type}'.")

    @staticmethod
    def _apply_drop(
        *,
        playbook: Playbook,
        entity_type: str,
        change: PipChange,
        pip_pk: int,
    ) -> None:
        cid = change.target_id
        if cid is None:
            raise ValidationError("DROP requires target_id.")

        if entity_type == PipChange.ENTITY_ACTIVITY:
            act = Activity.objects.select_related("workflow").get(pk=cid)
            if act.workflow.playbook_id != playbook.pk:
                raise ValidationError("Activity not in playbook.")
            wf_id = act.workflow_id
            act.delete()
            _renormalize_activity_orders(wf_id)
            logger.info("PIP apply DROP Activity pk=%s pip=%s", cid, pip_pk)
            return

        if entity_type == PipChange.ENTITY_WORKFLOW:
            wf = Workflow.objects.get(pk=cid, playbook_id=playbook.pk)
            wf_pk = wf.pk
            wf.delete()
            logger.info("PIP apply DROP Workflow pk=%s pip=%s", wf_pk, pip_pk)
            return

        if entity_type == PipChange.ENTITY_SKILL:
            Skill.objects.filter(pk=cid, playbook_id=playbook.pk).delete()
            logger.info("PIP apply DROP Skill pk=%s pip=%s", cid, pip_pk)
            return

        if entity_type == PipChange.ENTITY_AGENT:
            Agent.objects.filter(pk=cid, playbook_id=playbook.pk).delete()
            logger.info("PIP apply DROP Agent pk=%s pip=%s", cid, pip_pk)
            return

        if entity_type == PipChange.ENTITY_ARTIFACT:
            Artifact.objects.filter(pk=cid, playbook_id=playbook.pk).delete()
            logger.info("PIP apply DROP Artifact pk=%s pip=%s", cid, pip_pk)
            return

        if entity_type == PipChange.ENTITY_RULE:
            Rule.objects.filter(pk=cid, playbook_id=playbook.pk).delete()
            logger.info("PIP apply DROP Rule pk=%s pip=%s", cid, pip_pk)
            return

        if entity_type == PipChange.ENTITY_PHASE:
            ph = Phase.objects.get(pk=cid, playbook_id=playbook.pk)
            if ph.activities.exists():
                raise ValidationError(
                    "Cannot DROP Phase with assigned activities — reassign activities first."
                )
            ph.delete()
            logger.info("PIP apply DROP Phase pk=%s pip=%s", cid, pip_pk)
            return

        raise ValidationError(f"Unsupported DROP entity '{entity_type}'.")

    @staticmethod
    def build_target_state_context(
        *,
        pip: ProcessImprovementProposal,
        playbook: Playbook,
    ) -> tuple[str, dict[str, tuple[str, int]]]:
        """
        Dry-run apply all PIP changes and return post-apply summary plus ref map.

        :param pip: Parent proposal whose changes are applied in order.
        :param playbook: Released playbook row to mutate transiently.
        :return: ``(extended_summary, internal_ref_map)`` from rolled-back apply.
        :raises ValidationError: when changes cannot be applied.
        """
        from methodology.services.galdr_prompts import build_extended_playbook_summary

        changes = list(
            PipChange.objects.filter(pip=pip).order_by("order", "pk"),
        )
        logger.info(
            "PIP dry-run target state pip=%s playbook=%s change_count=%s",
            pip.pk,
            playbook.pk,
            len(changes),
        )
        with transaction.atomic():
            ref_map = PipApplyChangesService.apply_changes(
                pip=pip,
                accepted=changes,
                playbook=playbook,
            )
            summary = build_extended_playbook_summary(playbook)
            transaction.set_rollback(True)
        logger.info(
            "PIP dry-run target state complete pip=%s summary_chars=%s ref_count=%s",
            pip.pk,
            len(summary),
            len(ref_map),
        )
        return summary, ref_map

    @staticmethod
    def build_target_state_summary(
        *,
        pip: ProcessImprovementProposal,
        playbook: Playbook,
    ) -> str:
        """
        Apply all PIP changes in a rolled-back transaction and serialize result.

        Used by Galdr v2 to evaluate interdependent changes against target state.

        :param pip: Parent proposal whose changes are applied in order.
        :param playbook: Released playbook row to mutate transiently.
        :return: Extended textual summary of the post-apply playbook.
        :raises ValidationError: when changes cannot be applied.
        """
        summary, _ref_map = PipApplyChangesService.build_target_state_context(
            pip=pip,
            playbook=playbook,
        )
        return summary


@transaction.atomic
def _set_workflow_order(workflow: Workflow, position: int, pip_pk: int) -> None:
    """Move a workflow and renumber its siblings in stable order.

    :param workflow: Workflow in the PIP's validated playbook.
    :param position: One-based position; positions past the end append.
    :param pip_pk: PIP identifier for audit logging.
    :return: None; sibling orders are persisted atomically.
    :raises ValidationError: If position is not a positive integer.
    """
    if type(position) is not int or position < 1:
        raise ValidationError("display_order must be a positive integer.")
    siblings = list(
        Workflow.objects.select_for_update()
        .filter(playbook_id=workflow.playbook_id)
        .order_by("order", "pk")
    )
    siblings = [sibling for sibling in siblings if sibling.pk != workflow.pk]
    siblings.insert(min(position - 1, len(siblings)), workflow)
    for order, sibling in enumerate(siblings, start=1):
        if sibling.order != order:
            logger.info(
                "PIP workflow order pip=%s workflow=%s old=%s new=%s",
                pip_pk,
                sibling.pk,
                sibling.order,
                order,
            )
            Workflow.objects.filter(pk=sibling.pk).update(order=order)


def _bump_orders_after_activity(workflow_id: int, after_order: int) -> None:
    """Shift ``order`` for activities strictly after ``after_order`` (stable)."""
    to_shift = Activity.objects.filter(
        workflow_id=workflow_id,
        order__gt=after_order,
    ).order_by("-order")
    for act in to_shift:
        Activity.objects.filter(pk=act.pk).update(order=act.order + 1)


def _renormalize_activity_orders(workflow_id: int) -> None:
    """After deletes, consolidate ``order`` to 1…N gaps."""
    items = list(
        Activity.objects.filter(workflow_id=workflow_id).order_by("order", "pk")
    )
    for idx, act in enumerate(items, start=1):
        if act.order != idx:
            Activity.objects.filter(pk=act.pk).update(order=idx)


def bump_playbook_major_version_after_pip_apply(
    *,
    pip: ProcessImprovementProposal,
    playbook: Playbook,
    actor: AbstractBaseUser,
    summary_line: str,
) -> Decimal:
    """Publish the applied proposal on the next major playbook version.

    :param pip: Proposal whose accepted changes were applied. Example: PIP 42.
    :param playbook: Applied target playbook. Example: Accessible Forms Review.
    :param actor: Staff user recording publication. Example: mchen.
    :param summary_line: Description of the accepted edits. Example: "ADD Activity".
    :return: New major version. Example: Decimal("3.0") after version 2.0.
    :raises IntegrityError: If the playbook and publication history cannot be saved.
    """
    playbook.refresh_from_db()
    previous = playbook.version
    next_ver = playbook.compute_next_major_line_version()
    playbook.version = next_ver
    playbook.save(update_fields=["version", "updated_at"])
    summary = summary_line.strip()
    PlaybookVersion.objects.create(
        playbook=playbook,
        version_number=next_ver,
        snapshot_data=_pip_publication_snapshot(pip, playbook, previous),
        change_summary=summary,
        description=summary,
        is_major=True,
        source=VersionSource.PIP_SOURCE,
        pip=pip,
        created_by=actor,
    )
    logger.info(
        "Playbook pk=%s PIP-major bump %s→%s via pip=%s",
        playbook.pk,
        previous,
        next_ver,
        pip.pk,
    )
    return next_ver


def _pip_publication_snapshot(
    pip: ProcessImprovementProposal, playbook: Playbook, previous: Decimal
) -> dict[str, str | int | list[int]]:
    """Attest the applied approvals and category in the publication receipt.

    :param pip: Proposal with its persisted admin decisions. Example: PIP 42.
    :param playbook: Refreshed and updated target. Example: released Design playbook v3.
    :param previous: Version immediately before publication. Example: Decimal("2.0").
    :return: One snapshot binding the revision, approved change IDs and category.
    """
    accepted_change_ids = list(
        pip.changes.filter(admin_decision=PipChange.ADMIN_ACCEPT)
        .order_by("order", "pk")
        .values_list("pk", flat=True)
    )
    return {
        "pip_id": pip.pk,
        "playbook_name": playbook.name,
        "version_before": str(previous),
        "version_after": str(playbook.version),
        "accepted_change_ids": accepted_change_ids,
        "category": playbook.category,
    }
