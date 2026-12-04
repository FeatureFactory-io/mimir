"""Persist the public completion without acquiring award or decision capabilities."""

from __future__ import annotations

import logging
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from types import MappingProxyType
from typing import Any

from django.core.exceptions import ValidationError
from django.db import DatabaseError, transaction
from django.utils import timezone

from methodology.llm.base import BaseLLM, LLMResponse
from methodology.models import (
    AgentInteraction,
    ExpertProfile,
    ProcessImprovementProposal,
)
from methodology.models.agent_interaction import _CREDENTIAL
from methodology.services.contribution_summary_boundary import (
    _CORRELATION_ID,
    _MODEL_ID,
    PublicContributionSummaryBoundary,
    SummaryBoundaryError,
    SummaryBoundaryResult,
    SummaryTraceEvent,
    trace_as_agent_story,
)
from methodology.services.contribution_summary_prompts import (
    MAX_SUMMARY_TOKENS,
)
from methodology.services.public_contribution_evidence import (
    _MAX_DATABASE_ID,
    _SENSITIVE_TEXT,
)

logger = logging.getLogger(__name__)

_REFRESH = "ContributionSummaryService.refresh_for_submission"
_SUBJECT_REFRESH = "ContributionSummaryService.refresh_for_subject"
_WORKFLOW = "contribution_summary"
_UNKNOWN_MODEL = "unknown"
_MILLISECONDS_PER_SECOND = 1000
_TOKENS_PER_RATE_UNIT = Decimal(1_000_000)
_LATENCY_PRECISION = Decimal("0.001")
_COST_PRECISION = Decimal("0.0000000001")
_PROFILE_METADATA_FIELDS = (
    "summary_status",
    "summary_error_code",
    "last_summary_correlation_id",
)
_LIFECYCLE_BEATS = frozenset({"entry", "domain_write", "failure", "exit"})


@dataclass(frozen=True)
class SummaryRefreshResult:
    """Safe attempt result; contains no generated prose or provider error body."""

    outcome: str
    summary_updated: bool
    interaction_id: int | None
    correlation_id: str


class ContributionSummaryService:
    """Delegate once, preserve last-good prose and persist independent telemetry."""

    def __init__(
        self,
        boundary: PublicContributionSummaryBoundary,
        llm: BaseLLM,
        rates: Mapping[str, tuple[Decimal, Decimal]],
        clock: Callable[[], float],
    ) -> None:
        """Inject the real completion boundary, provider, rates and monotonic clock.

        :param boundary: S27 read-only collaborator. Example: PublicContributionSummaryBoundary(...).
        :param llm: Sole provider seam. Example: ScriptedLLM([...]).
        :param rates: Optional model rates. Example: {} for unknown.
        :param clock: Monotonic seconds. Example: time.monotonic.
        :return: None. Example: None.
        :raises ValueError: For invalid dependencies.
        """
        if not (
            isinstance(boundary, PublicContributionSummaryBoundary)
            and isinstance(llm, BaseLLM)
            and callable(llm.complete)
            and isinstance(llm.model_id, str)
            and _MODEL_ID.fullmatch(llm.model_id)
            and not _SENSITIVE_TEXT.search(llm.model_id)
            and not _CREDENTIAL.search(llm.model_id)
            and isinstance(rates, Mapping)
            and callable(clock)
        ):
            raise ValueError("A valid contribution summary composition is required.")
        for model, pair in rates.items():
            if (
                not isinstance(model, str)
                or not _MODEL_ID.fullmatch(model)
                or not isinstance(pair, tuple)
                or len(pair) != 2
                or any(
                    not isinstance(rate, Decimal) or not rate.is_finite() or rate < 0
                    for rate in pair
                )
            ):
                raise ValueError(
                    "Contribution summary rates must be finite decimal pairs."
                )
        self._boundary = boundary
        self._llm = llm
        self._rates = MappingProxyType(dict(rates))
        self._clock = clock

    def refresh_for_submission(
        self, pip_id: int, correlation_id: str
    ) -> SummaryRefreshResult:
        """Refresh once for a valid processing PIP, without deciding or awarding.

        Validate IDs, load the real submitter, then delegate exactly once to
        S27. Successful storage replaces text/time together. Failed attempts
        retain both last-good fields and record safe failure metadata.
        Provider work occurs outside row locks.

        :param pip_id: Processing proposal ID. Example: 7301.
        :param correlation_id: Safe ID of at most 100 characters. Example: "cedar-submit-01".
        :return: Safe outcome. Example: SummaryRefreshResult("success", True, 8, "cedar-submit-01").
        :raises ValueError: For malformed boundary identifiers.
        """
        self._validate_identifiers(pip_id, correlation_id)
        subject_id = self._processing_subject(pip_id)
        if subject_id is None:
            logger.info(
                "%s | branch | pip_id=%s correlation_id=%s reason=stale_submission",
                _REFRESH,
                pip_id,
                correlation_id,
            )
            return SummaryRefreshResult("skipped", False, None, correlation_id)
        logger.info(
            "%s | entry | subject_id=%s pip_id=%s correlation_id=%s",
            _REFRESH,
            subject_id,
            pip_id,
            correlation_id,
        )
        started_at = self._clock()
        try:
            completed = self._complete_boundary(subject_id, correlation_id)
        except SummaryBoundaryError as error:
            return self._handle_boundary_failure(
                subject_id, pip_id, correlation_id, error, started_at
            )
        return self._store_completed(
            subject_id, pip_id, correlation_id, completed, started_at
        )

    def refresh_for_subject(
        self, subject_id: int, correlation_id: str
    ) -> SummaryRefreshResult:
        """Refresh public prose for an account without a processing proposal.

        Reuse the public evidence boundary, prompt, and validator. Successful
        storage uses the same profile fields as a submission success. A
        boundary failure keeps the last good paragraph and records failure
        metadata. This path does not create a proposal or award Karma.

        :param subject_id: Existing account ID. Example: 42.
        :param correlation_id: Safe run ID. Example: "backfill-nora".
        :return: Safe outcome. Example: SummaryRefreshResult("success", True, None, "backfill-nora").
        :raises ValueError: For a malformed subject ID or correlation ID.
        """
        self._validate_subject_correlation(subject_id, correlation_id)
        logger.info(
            "%s | entry | subject_id=%s model=%s correlation_id=%s",
            _SUBJECT_REFRESH,
            subject_id,
            self._llm.model_id,
            correlation_id,
        )
        try:
            completed = self._boundary.complete(
                subject_id, llm=self._llm, correlation_id=correlation_id
            )
        except SummaryBoundaryError as error:
            return self._store_subject_failure(subject_id, correlation_id, error.code)
        return self._store_subject_success(subject_id, correlation_id, completed.text)

    def _store_subject_success(
        self, subject_id: int, correlation_id: str, text: str
    ) -> SummaryRefreshResult:
        """Store a validated paragraph on the subject's expert profile.

        :param subject_id: Profile owner. Example: 42.
        :param correlation_id: Safe run ID. Example: "backfill-nora".
        :param text: Validated public paragraph. Example: "Nora maintains the workshop starter."
        :return: Success result without an interaction row. Example: SummaryRefreshResult("success", True, None, "backfill-nora").
        :raises DatabaseError: When the profile save fails.
        """
        with transaction.atomic():
            profile = self._lock_profile(subject_id)
            self._write_success_profile(profile, text, correlation_id, timezone.now())
        logger.info(
            "%s | exit | outcome=success summary_updated=true karma_awarded=0 correlation_id=%s",
            _SUBJECT_REFRESH,
            correlation_id,
        )
        return SummaryRefreshResult("success", True, None, correlation_id)

    def _store_subject_failure(
        self, subject_id: int, correlation_id: str, code: str
    ) -> SummaryRefreshResult:
        """Record failure metadata and keep the last good paragraph.

        :param subject_id: Profile owner. Example: 42.
        :param correlation_id: Safe run ID. Example: "backfill-nora".
        :param code: Sanitized boundary reason. Example: "provider_failed".
        :return: Failure result. Example: SummaryRefreshResult("failure", False, None, "backfill-nora").
        """
        logger.info(
            "%s | error | outcome=failure reason_code=%s correlation_id=%s",
            _SUBJECT_REFRESH,
            code,
            correlation_id,
        )
        try:
            retained = self._write_subject_failure(subject_id, correlation_id, code)
        except DatabaseError, ValidationError:
            logger.error(
                "%s | error | reason_code=storage_failed correlation_id=%s",
                _SUBJECT_REFRESH,
                correlation_id,
            )
            return SummaryRefreshResult("failure", False, None, correlation_id)
        logger.info(
            "%s | branch | last_good_retained=%s karma_awarded=0 correlation_id=%s",
            _SUBJECT_REFRESH,
            str(retained).lower(),
            correlation_id,
        )
        return SummaryRefreshResult("failure", False, None, correlation_id)

    def _write_subject_failure(
        self, subject_id: int, correlation_id: str, code: str
    ) -> bool:
        """Lock the profile and store failure metadata only.

        :param subject_id: Profile owner. Example: 42.
        :param correlation_id: Safe run ID. Example: "backfill-nora".
        :param code: Sanitized boundary reason. Example: "provider_failed".
        :return: Whether a previous paragraph was kept. Example: False.
        :raises DatabaseError: When the metadata save fails.
        """
        with transaction.atomic():
            profile = self._lock_profile(subject_id)
            retained = bool(profile.contribution_summary.strip())
            self._write_failure_profile(profile, code, correlation_id)
        return retained

    @staticmethod
    def _validate_subject_correlation(subject_id: int, correlation_id: str) -> None:
        """Reject an unsafe subject refresh before calling the provider.

        :param subject_id: Account ID. Example: 42.
        :param correlation_id: Safe run ID. Example: "backfill-nora".
        :return: None. Example: None for a valid pair.
        :raises ValueError: For a boolean, nonpositive ID, or unsafe correlation ID.
        """
        if type(subject_id) is not int or not 0 < subject_id <= _MAX_DATABASE_ID:
            raise ValueError("A positive subject ID is required.")
        if (
            not isinstance(correlation_id, str)
            or not _CORRELATION_ID.fullmatch(correlation_id)
            or _SENSITIVE_TEXT.search(correlation_id)
            or _CREDENTIAL.search(correlation_id)
        ):
            raise ValueError("A safe processing correlation ID is required.")

    @staticmethod
    def _validate_identifiers(pip_id: int, correlation_id: str) -> None:
        """Reject invalid IDs before querying or consuming a provider turn.

        :param pip_id: Positive proposal ID. Example: 7301.
        :param correlation_id: Safe bounded run ID. Example: "cedar-submit-01".
        :return: None. Example: None for valid IDs.
        :raises ValueError: For invalid IDs, including booleans.
        """
        if type(pip_id) is not int or not 0 < pip_id <= _MAX_DATABASE_ID:
            raise ValueError("A positive PIP ID is required.")
        if (
            not isinstance(correlation_id, str)
            or not _CORRELATION_ID.fullmatch(correlation_id)
            or _SENSITIVE_TEXT.search(correlation_id)
            or _CREDENTIAL.search(correlation_id)
        ):
            raise ValueError("A safe processing correlation ID is required.")

    @staticmethod
    def _processing_subject(pip_id: int) -> int | None:
        """Read the submitter only for an existing processing_galdr proposal.

        A stale/missing/creatorless proposal returns None without a boundary
        call. This does not expand PIP permissions or manufacture an actor.

        :param pip_id: Positive proposal ID. Example: 7301.
        :return: Real creator ID or None. Example: 42.
        :raises ValueError: For a malformed proposal ID.
        """
        if type(pip_id) is not int or not 0 < pip_id <= _MAX_DATABASE_ID:
            raise ValueError("A positive PIP ID is required.")
        return (
            ProcessImprovementProposal.objects.filter(
                pk=pip_id, status=ProcessImprovementProposal.STATUS_PROCESSING_GALDR
            )
            .values_list("created_by_id", flat=True)
            .first()
        )

    def _complete_boundary(
        self, subject_id: int, correlation_id: str
    ) -> SummaryBoundaryResult:
        """Delegate once to S27 with the injected port; add no model path.

        :param subject_id: Real submitter ID. Example: 42.
        :param correlation_id: Safe run identifier. Example: "cedar-submit-01".
        :return: S27 result. Example: SummaryBoundaryResult(text, response, trace).
        :raises SummaryBoundaryError: For sanitized boundary failure.
        """
        logger.info(
            "%s | config | workflow=%s model=%s max_tokens=%s tools=none correlation_id=%s",
            _REFRESH,
            _WORKFLOW,
            self._llm.model_id,
            MAX_SUMMARY_TOKENS,
            correlation_id,
        )
        return self._boundary.complete(
            subject_id, llm=self._llm, correlation_id=correlation_id
        )

    def _store_completed(
        self,
        subject_id: int,
        pip_id: int,
        correlation_id: str,
        completed: SummaryBoundaryResult,
        started_at: float,
    ) -> SummaryRefreshResult:
        """Persist success or route storage failure through safe recovery.

        Measured latency covers the bounded completion boundary, including its
        query/prompt/validation work; it is not advertised as vendor-only latency.

        :param subject_id: Profile owner. Example: 42.
        :param pip_id: Trigger proposal. Example: 7301.
        :param correlation_id: Safe run ID. Example: "cedar-submit-01".
        :param completed: Authentic validated S27 result. Example: completed prose.
        :param started_at: Monotonic boundary start. Example: 100.0.
        :return: Stored success or recovered failure. Example: success result.
        :raises ValueError: For inconsistent internal metadata.
        """
        latency_ms = self._elapsed_ms(started_at)
        validated = next(
            event.details for event in completed.trace if event.beat == "validation"
        )
        logger.info(
            "%s | validation | %s correlation_id=%s",
            _REFRESH,
            validated,
            correlation_id,
        )
        try:
            result = self._persist_success(
                subject_id, pip_id, correlation_id, completed, latency_ms
            )
        except DatabaseError, ValidationError:
            return self._record_failure(
                subject_id,
                pip_id,
                correlation_id,
                "storage_failed",
                completed.trace,
                completed.response,
                latency_ms,
            )
        logger.info(
            "%s | exit | outcome=success summary_updated=true interaction_id=%s "
            "karma_awarded=0 correlation_id=%s",
            _REFRESH,
            result.interaction_id,
            correlation_id,
        )
        return result

    def _persist_success(
        self,
        subject_id: int,
        pip_id: int,
        correlation_id: str,
        completed: SummaryBoundaryResult,
        latency_ms: Decimal,
    ) -> SummaryRefreshResult:
        """Atomically update last-good fields and persist the completed trace.

        Lock/create ExpertProfile after completion. Preserve S27 events, append
        an actual domain_write after the save and an orchestration exit, then
        create AgentInteraction in the same transaction. No award writes occur.

        :param subject_id: Profile owner. Example: 42.
        :param pip_id: Trigger proposal. Example: 7301.
        :param correlation_id: Safe run ID. Example: "cedar-submit-01".
        :param completed: Validated boundary result. Example: public paragraph.
        :param latency_ms: Measured boundary duration. Example: Decimal("125.000").
        :return: Safe success result. Example: SummaryRefreshResult("success", True, 8, "cedar-submit-01").
        :raises DatabaseError: When atomic storage fails.
        """
        trace = (
            SummaryTraceEvent(
                "entry",
                f"subject_id={subject_id} pip_id={pip_id} correlation_id={correlation_id}",
            ),
            *completed.trace,
        )
        with transaction.atomic():
            profile = self._lock_profile(subject_id)
            self._write_success_profile(
                profile, completed.text, correlation_id, timezone.now()
            )
            trace = self._append_event(
                trace, "domain_write", f"profile_id={profile.pk} summary_updated=true"
            )
            trace = self._append_event(
                trace, "exit", "outcome=success summary_updated=true karma_awarded=0"
            )
            interaction = AgentInteraction(
                subject_id=subject_id,
                pip_id=pip_id,
                correlation_id=correlation_id,
                outcome=AgentInteraction.Outcome.SUCCESS,
                events=self._serialize_trace(trace),
                **self._interaction_values(completed.response, latency_ms),
            )
            interaction.full_clean()
            interaction.save(force_insert=True)
        return SummaryRefreshResult("success", True, interaction.pk, correlation_id)

    def _handle_boundary_failure(
        self,
        subject_id: int,
        pip_id: int,
        correlation_id: str,
        error: SummaryBoundaryError,
        started_at: float,
    ) -> SummaryRefreshResult:
        """Preserve the authentic partial trace and recover without another turn.

        :param subject_id: Profile owner. Example: 42.
        :param pip_id: Trigger proposal. Example: 7301.
        :param correlation_id: Safe run ID. Example: "cedar-submit-01".
        :param error: S27 sanitized typed error. Example: code="provider_failed".
        :param started_at: Monotonic boundary start. Example: 100.0.
        :return: Failure result. Example: SummaryRefreshResult("failure", False, 9, "cedar-submit-01").
        :raises ValueError: For inconsistent internal metadata.
        """
        return self._record_failure(
            subject_id,
            pip_id,
            correlation_id,
            error.code,
            error.trace,
            error.response,
            self._elapsed_ms(started_at),
        )

    def _record_failure(
        self,
        subject_id: int,
        pip_id: int,
        correlation_id: str,
        code: str,
        trace: tuple[SummaryTraceEvent, ...],
        response: LLMResponse | None,
        latency_ms: Decimal,
    ) -> SummaryRefreshResult:
        """Attempt failure storage, retaining last-good prose even if storage fails.

        Preserve S27 events and delegate failure storage. If recording itself
        fails, emit a body-free storage-failure log and return
        interaction_id=None; existing Galdr assessment must still proceed.

        :param subject_id: Profile owner. Example: 42.
        :param pip_id: Trigger proposal. Example: 7301.
        :param correlation_id: Safe run ID. Example: "cedar-submit-01".
        :param code: Sanitized reason. Example: "provider_failed".
        :param trace: Authentic partial boundary events. Example: entry and llm_call.
        :param response: Available normalized response. Example: None on provider error.
        :param latency_ms: Measured elapsed duration. Example: Decimal("125").
        :return: Safe failure result. Example: SummaryRefreshResult("failure", False, None, "cedar-submit-01").
        :raises ValueError: For an invalid internal reason code.
        """
        logger.info(
            "%s | error | outcome=failure reason_code=%s correlation_id=%s",
            _REFRESH,
            code,
            correlation_id,
        )
        trace = (
            SummaryTraceEvent(
                "entry",
                f"subject_id={subject_id} pip_id={pip_id} correlation_id={correlation_id}",
            ),
            *trace,
        )
        interaction_id = None
        try:
            interaction_id = self._persist_failure(
                subject_id, pip_id, correlation_id, code, trace, response, latency_ms
            )
        except DatabaseError, ValidationError:
            logger.error(
                "%s | error | reason_code=storage_failed correlation_id=%s",
                _REFRESH,
                correlation_id,
            )
        logger.info(
            "%s | exit | outcome=failure summary_updated=false pip_lifecycle=unchanged "
            "interaction_id=%s correlation_id=%s",
            _REFRESH,
            interaction_id if interaction_id is not None else "none",
            correlation_id,
        )
        return SummaryRefreshResult("failure", False, interaction_id, correlation_id)

    def _persist_failure(
        self,
        subject_id: int,
        pip_id: int,
        correlation_id: str,
        code: str,
        trace: tuple[SummaryTraceEvent, ...],
        response: LLMResponse | None,
        latency_ms: Decimal,
    ) -> int:
        """Atomically update failure metadata and create a body-free interaction.

        Do not assign contribution_summary or summary_updated_at. Record
        summary_status=FAILURE, summary_error_code and correlation only.

        :param subject_id: Profile owner. Example: 42.
        :param pip_id: Trigger proposal. Example: 7301.
        :param correlation_id: Safe run ID. Example: "cedar-submit-01".
        :param code: Sanitized reason. Example: "output_validation_failed".
        :param trace: Lifecycle entry followed by actual boundary events.
        :param response: Optional received response. Example: rejected LLMResponse.
        :param latency_ms: Measured duration. Example: Decimal("125").
        :return: Persisted interaction ID. Example: 9.
        :raises DatabaseError: When storage fails.
        """
        with transaction.atomic():
            profile = self._lock_profile(subject_id)
            retained = bool(profile.contribution_summary.strip())
            failure_details = f"reason_code={code}"
            if retained:
                failure_details += " last_good_retained=true"
            trace = self._append_event(trace, "failure", failure_details)
            trace = self._append_event(
                trace,
                "exit",
                "outcome=failure summary_updated=false karma_awarded=0 pip_lifecycle=unchanged",
            )
            self._write_failure_profile(profile, code, correlation_id)
            interaction = AgentInteraction(
                subject_id=subject_id,
                pip_id=pip_id,
                correlation_id=correlation_id,
                outcome=AgentInteraction.Outcome.FAILURE,
                error_code=code,
                events=self._serialize_trace(trace),
                **self._interaction_values(response, latency_ms),
            )
            interaction.full_clean()
            interaction.save(force_insert=True)
        logger.info(
            "%s | branch | last_good_retained=%s karma_awarded=0 correlation_id=%s",
            _REFRESH,
            str(retained).lower(),
            correlation_id,
        )
        return interaction.pk

    @staticmethod
    def _lock_profile(subject_id: int) -> ExpertProfile:
        """Create if needed and lock the one-to-one profile inside the caller's atomic.

        :param subject_id: Existing account ID. Example: 42.
        :return: Locked profile. Example: Maria's ExpertProfile.
        :raises DatabaseError: For failed creation/locking.
        """
        profile, _ = ExpertProfile.objects.select_for_update().get_or_create(
            user_id=subject_id
        )
        return profile

    @staticmethod
    def _write_success_profile(
        profile: ExpertProfile,
        text: str,
        correlation_id: str,
        updated_at: datetime,
    ) -> None:
        """Update only canonical S03 summary fields after boundary validation.

        Set contribution_summary, summary_updated_at, SUCCESS status, empty
        error code and last_summary_correlation_id. Numeric/account data stay
        outside this write.

        :param profile: Locked profile. Example: Maria's ExpertProfile.
        :param text: Validated last-good replacement. Example: "Published facts.".
        :param correlation_id: Safe run ID. Example: "cedar-submit-01".
        :param updated_at: Successful refresh time. Example: timezone.now().
        :return: None. Example: None after saving selected fields.
        :raises DatabaseError: When the save fails.
        """
        profile.contribution_summary = text
        profile.summary_updated_at = updated_at
        profile.summary_status = ExpertProfile.SummaryStatus.SUCCESS
        profile.summary_error_code = ""
        profile.last_summary_correlation_id = correlation_id
        profile.full_clean()
        profile.save(
            update_fields=(
                "contribution_summary",
                "summary_updated_at",
                *_PROFILE_METADATA_FIELDS,
            )
        )

    @staticmethod
    def _write_failure_profile(
        profile: ExpertProfile, code: str, correlation_id: str
    ) -> None:
        """Update failure metadata while preserving last-good text and time.

        :param profile: Locked profile. Example: Maria's ExpertProfile.
        :param code: Sanitized error category. Example: "provider_failed".
        :param correlation_id: Safe run ID. Example: "cedar-submit-01".
        :return: None. Example: None after metadata-only save.
        :raises DatabaseError: When the metadata save fails.
        """
        profile.summary_status = ExpertProfile.SummaryStatus.FAILURE
        profile.summary_error_code = code
        profile.last_summary_correlation_id = correlation_id
        profile.full_clean()
        profile.save(update_fields=_PROFILE_METADATA_FIELDS)

    @staticmethod
    def _append_event(
        trace: tuple[SummaryTraceEvent, ...], beat: str, details: str
    ) -> tuple[SummaryTraceEvent, ...]:
        """Preserve authentic S27 events and append one safe lifecycle event.

        Boundary exit events describe completion; the appended exit describes
        orchestration/storage. Do not remove/reorder existing events.

        :param trace: Authentic events. Example: completed boundary trace.
        :param beat: Lifecycle beat. Example: "domain_write".
        :param details: Safe identifiers/outcome. Example: "profile_id=42 summary_updated=true".
        :return: Extended immutable trace. Example: boundary events plus domain_write.
        :raises ValueError: For unsupported beats or unsafe details.
        """
        if beat not in _LIFECYCLE_BEATS or not isinstance(details, str) or not details:
            raise ValueError("Invalid contribution summary lifecycle event.")
        return (*trace, SummaryTraceEvent(beat, details))

    @staticmethod
    def _serialize_trace(trace: tuple[SummaryTraceEvent, ...]) -> list[dict[str, str]]:
        """Serialize safe event pairs without copying response/thinking bodies.

        :param trace: Authentic immutable events. Example: boundary plus domain_write.
        :return: JSON-compatible event objects. Example: [{"beat": "exit", "details": "outcome=success"}].
        :raises ValueError: For malformed or unsafe trace data.
        """
        return trace_as_agent_story(trace)["events"]

    def _interaction_values(
        self, response: LLMResponse | None, latency_ms: Decimal
    ) -> dict[str, Any]:
        """Normalize supplied usage and optional configured-rate cost.

        If storage rejects the returned model identifier, retain actual usage with
        unknown model and cost. The trace retains the safe requested model.

        :param response: Available response. Example: None on provider failure.
        :param latency_ms: Measured bounded-call duration. Example: Decimal("125").
        :return: Safe measurement fields. Example: {"input_tokens": None, "estimated_cost_usd": None}.
        :raises ValueError: For invalid normalized metadata.
        """
        model = (response.model if response is not None else "") or self._llm.model_id
        unsafe_model = _CREDENTIAL.search(model) is not None
        usage = response.usage if response is not None else {}
        input_tokens, output_tokens = (
            usage.get("input_tokens"),
            usage.get("output_tokens"),
        )
        return {
            "model": _UNKNOWN_MODEL if unsafe_model else model,
            "input_tokens": input_tokens,
            "output_tokens": output_tokens,
            "latency_ms": latency_ms,
            "estimated_cost_usd": (
                None
                if unsafe_model
                else self._estimated_cost(model, input_tokens, output_tokens)
            ),
        }

    def _estimated_cost(
        self, model: str, input_tokens: int | None, output_tokens: int | None
    ) -> Decimal | None:
        """Calculate cost only when both usage and model rates are known.

        :param model: Normalized model ID. Example: "scripted".
        :param input_tokens: Supplied usage or unknown. Example: 120.
        :param output_tokens: Supplied usage or unknown. Example: 40.
        :return: Estimated USD or unknown. Example: None without rates.
        :raises ValueError: For invalid negative token counts.
        """
        if any(
            tokens is not None and (type(tokens) is not int or tokens < 0)
            for tokens in (input_tokens, output_tokens)
        ):
            raise ValueError("Token usage must be nonnegative integer counts.")
        rates = self._rates.get(model)
        if rates is None or input_tokens is None or output_tokens is None:
            return None
        input_rate, output_rate = rates
        cost = (
            input_rate * input_tokens + output_rate * output_tokens
        ) / _TOKENS_PER_RATE_UNIT
        return cost.quantize(_COST_PRECISION)

    def _elapsed_ms(self, started_at: float) -> Decimal:
        """Measure nonnegative monotonic boundary duration.

        :param started_at: Captured start. Example: 100.0.
        :return: Milliseconds. Example: Decimal("125.000").
        :raises ValueError: For invalid/nonmonotonic measurements.
        """
        elapsed = Decimal(str(self._clock() - started_at)) * _MILLISECONDS_PER_SECOND
        if not elapsed.is_finite() or elapsed < 0:
            raise ValueError("Invalid monotonic summary duration.")
        return elapsed.quantize(_LATENCY_PRECISION)
