"""Bind the cloud-managed Mimir PIP submission account inside the owning application."""
from __future__ import annotations

import json
import sys

from django.contrib.auth import get_user_model
from django.contrib.auth.hashers import make_password
from django.db import transaction

USERNAME = "heimdall-cloud-operations"
PASSWORD_LENGTH = 64


def bind_submitter(grant: dict[str, str]) -> int:
    """Create the nonstaff account or verify its original binding on a retry.

    :param grant: Dedicated Secrets Manager credential read only on the approved host.
    :return: Verified Mimir service user ID.
    :raises ValueError: If the grant or existing identity does not match.

    Example: bind_submitter(grant)
    """
    password = grant.get("password")
    if grant.get("username") != USERNAME or not isinstance(password, str) or len(password) != PASSWORD_LENGTH:
        raise ValueError("Unexpected Mimir submission credential binding")
    with transaction.atomic():
        user, _ = get_user_model().objects.get_or_create(username=USERNAME, defaults={"password": make_password(password)})
        if not user.is_active or user.is_staff or user.is_superuser or not user.check_password(password):
            raise ValueError("Mimir submission account conflicts with the managed identity")
        if user.groups.exists() or user.user_permissions.exists():
            raise ValueError("Mimir submission account has unexpected additional permissions")
        return user.pk


if __name__ == "__main__":
    print("Verified nonstaff Mimir submitter ID", bind_submitter(json.load(sys.stdin)))
