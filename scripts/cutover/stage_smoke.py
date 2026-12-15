"""Synthetic account journey over container loopback, invoked through signed SSM."""

import os
import secrets

import django
import requests


def main(port: int = 8000) -> None:
    django.setup()
    from django.contrib.auth import get_user_model
    from accounts.models import UserEmailVerification
    from mimir.release import verify_database_binding

    if os.environ.get("MIMIR_RELEASE_MODE") != "staging" or not os.environ[
        "MIMIR_EXPECT_DB"
    ].startswith("mimir_stage_"):
        raise RuntimeError("Synthetic identities require a qualified staging clone")
    verify_database_binding()
    username, password = "cutover-" + secrets.token_hex(8), secrets.token_urlsafe(32)
    user = get_user_model().objects.create_user(username=username, password=password)
    try:
        UserEmailVerification.objects.update_or_create(
            user=user, defaults={"is_verified": True}
        )
        with requests.Session() as session:
            session.trust_env = False
            root = f"http://localhost:{port}"
            login = root + "/auth/user/login/"
            for path in (
                "/auth/user/login/",
                "/api/playbooks/",
                "/api/feedback/report/",
            ):
                if (
                    session.get(
                        root + path, timeout=8, allow_redirects=False
                    ).status_code
                    != 503
                ):
                    raise RuntimeError("Staged origin allowed ordinary credentials")
            session.headers["X-Mimir-Stage-Key"] = os.environ["MIMIR_STAGE_KEY"]
            page = session.get(login, timeout=8, allow_redirects=False)
            page.raise_for_status()
            csrf = session.cookies["csrftoken"]
            # Restricted loopback only. Secure cookies use explicit header on this local transport.
            response = session.post(
                login,
                data={
                    "username": username,
                    "password": password,
                    "csrfmiddlewaretoken": csrf,
                },
                headers={"Cookie": "csrftoken=" + csrf},
                timeout=8,
                allow_redirects=False,
            )
            if (
                response.status_code != 302
                or response.headers.get("Location") != "/dashboard/"
            ):
                raise RuntimeError("Staged sign-in failed")
            dash = session.get(
                root + "/dashboard/",
                headers={"Cookie": "sessionid=" + session.cookies["sessionid"]},
                timeout=8,
                allow_redirects=False,
            )
            if dash.status_code != 200 or b"dashboard" not in dash.content.lower():
                raise RuntimeError("Authenticated dashboard smoke failed")
    finally:
        user.delete()
    print("private staged sign-in and dashboard passed")


if __name__ == "__main__":
    main()
