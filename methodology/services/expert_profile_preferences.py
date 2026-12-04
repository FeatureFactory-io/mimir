"""Read and write Experts privacy preferences on ExpertProfile."""

from __future__ import annotations

import logging

from django.contrib.auth.models import AbstractUser
from django.db import transaction

from methodology.models import ExpertProfile

logger = logging.getLogger(__name__)
_SAVE_LOG = "profile_privacy_save"
_DEFAULT_SHOW = True
_DEFAULT_SHARE = True


def read_privacy_preferences(user_id: int) -> tuple[bool, bool]:
    """Return listing and email-sharing flags, defaulting both to on.

    :param user_id: Account primary key. Example: 42.
    :return: `(show_on_experts, share_email)`. Example: (True, True).
    :raises ValueError: For a nonpositive account id.
    """
    if type(user_id) is not int or user_id <= 0:
        raise ValueError("Account id must be a positive integer.")
    row = (
        ExpertProfile.objects.filter(user_id=user_id)
        .values_list("show_on_experts", "share_email")
        .first()
    )
    if row is None:
        return _DEFAULT_SHOW, _DEFAULT_SHARE
    return row


def is_listed_on_experts(user_id: int) -> bool:
    """Whether the account should appear on public Experts surfaces.

    :param user_id: Account primary key. Example: 42.
    :return: True when listed or no profile row exists. Example: True.
    :raises ValueError: For a nonpositive account id.
    """
    show_on_experts, _ = read_privacy_preferences(user_id)
    return show_on_experts


def load_listing_flags(user_ids: tuple[int, ...]) -> dict[int, bool]:
    """Batch-read listing flags for many accounts.

    :param user_ids: Distinct positive account keys. Example: (1, 2).
    :return: Map of user id to listed flag. Example: {1: True}.
    :raises ValueError: For invalid ids in the sequence.
    """
    if any(type(user_id) is not int or user_id <= 0 for user_id in user_ids):
        raise ValueError("Account ids must be positive integers.")
    stored = dict(
        ExpertProfile.objects.filter(user_id__in=user_ids).values_list(
            "user_id", "show_on_experts"
        )
    )
    return {user_id: stored.get(user_id, _DEFAULT_SHOW) for user_id in user_ids}


def load_share_email_by_username(usernames: tuple[str, ...]) -> dict[str, bool]:
    """Batch-read email-sharing flags keyed by username.

    :param usernames: Distinct public usernames. Example: ("mrodriguez",).
    :return: Username to share flag. Example: {"mrodriguez": True}.
    :raises ValueError: For empty or invalid usernames.
    """
    from django.contrib.auth import get_user_model

    if not usernames:
        return {}
    user_model = get_user_model()
    username_field = user_model._meta.get_field("username")
    for username in usernames:
        if not isinstance(username, str):
            raise ValueError("Each username must be a string.")
        username_field.clean(username, None)
    user_ids = dict(
        user_model.objects.filter(username__in=usernames).values_list(
            "username", "id"
        )
    )
    profile_flags = dict(
        ExpertProfile.objects.filter(user_id__in=user_ids.values()).values_list(
            "user_id", "share_email"
        )
    )
    return {
        username: profile_flags.get(user_ids[username], _DEFAULT_SHARE)
        for username in usernames
        if username in user_ids
    }


@transaction.atomic
def save_privacy_preferences(
    owner: AbstractUser,
    *,
    show_on_experts: bool,
    share_email: bool,
    request_id: str,
) -> bool:
    """Persist both privacy flags for the authenticated owner.

    :param owner: Signed-in account. Example: Maria's user row.
    :param show_on_experts: Listing preference. Example: False.
    :param share_email: Reach out sharing preference. Example: True.
    :param request_id: Safe correlation id. Example: "cedar-privacy-01".
    :return: True when a new profile row was created. Example: False.
    :raises ValueError: For invalid boolean types or correlation id.
    :raises TypeError: If owner is not a user instance.
    """
    if type(show_on_experts) is not bool or type(share_email) is not bool:
        raise ValueError("Privacy flags must be booleans.")
    if not isinstance(owner, AbstractUser) or owner.pk is None:
        raise TypeError("Privacy save requires an authenticated user.")
    logger.info(
        "%s | beat=entry actor_user_id=%s request_id=%s",
        _SAVE_LOG,
        owner.pk,
        request_id,
    )
    profile, created = ExpertProfile.objects.get_or_create(
        user_id=owner.pk,
        defaults={
            "show_on_experts": show_on_experts,
            "share_email": share_email,
        },
    )
    if not created:
        profile.show_on_experts = show_on_experts
        profile.share_email = share_email
        profile.save(update_fields=["show_on_experts", "share_email"])
    logger.info(
        "%s | beat=branch show_on_experts=%s share_email=%s created=%s request_id=%s",
        _SAVE_LOG,
        show_on_experts,
        share_email,
        created,
        request_id,
    )
    logger.info(
        "%s | beat=exit actor_user_id=%s request_id=%s",
        _SAVE_LOG,
        owner.pk,
        request_id,
    )
    return created