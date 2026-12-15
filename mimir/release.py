"""Release probes and stage-only request isolation for the hosted Mimir image."""

import hashlib
import hmac
import os

from django.db import connection
from django.http import HttpRequest, HttpResponse, JsonResponse
from django.views.decorators.http import require_GET

PROBE_PATH = "/__cutover__/probe"
LOGIN_PATH = "/auth/user/login/"


def verify_database_binding() -> str:
    """Assert the observed DB and role match this deployment, return opaque identity."""
    with connection.cursor() as cur:
        cur.execute("SELECT current_database(), current_user")
        name, user = cur.fetchone()
    expected = (os.environ["MIMIR_EXPECT_DB"], os.environ["MIMIR_EXPECT_ROLE"])
    if (name, user) != expected:
        raise RuntimeError("Release database identity mismatch")
    return hashlib.sha256(name.encode()).hexdigest()


class ReleaseBoundaryMiddleware:
    """Reject all normal requests while the clone or verification slot is private."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        mode = os.getenv("MIMIR_RELEASE_MODE")
        if mode in {"staging", "verify"} and request.path not in {
            "/health/",
            PROBE_PATH,
        }:
            token = os.getenv("MIMIR_STAGE_KEY", "")
            supplied = request.headers.get("X-Mimir-Stage-Key", "")
            if (
                mode == "verify"
                or request.META.get("REMOTE_ADDR") not in {"127.0.0.1", "::1"}
                or not token
                or not hmac.compare_digest(token, supplied)
            ):
                return HttpResponse("Service temporarily unavailable", status=503)
        return self.get_response(request)


@require_GET
def release_probe(request):
    """Perform a bounded read-only sign-in journey and return observed DB identity."""
    if os.getenv("MIMIR_RELEASE_MODE") not in {"staging", "verify", "live"}:
        return HttpResponse(status=404)
    marker = verify_database_binding()
    # The probe accepts no caller-supplied path, session or credential.
    from django.contrib.auth.models import User

    User.objects.order_by("pk").values_list("pk", flat=True).first()
    from accounts.views import login_view
    from django.contrib.auth.models import AnonymousUser

    probe = HttpRequest()
    probe.method, probe.path, probe.user = "GET", LOGIN_PATH, AnonymousUser()
    probe.META["HTTP_HOST"] = "localhost"
    response = login_view(probe)
    if response.status_code != 200 or b"password" not in response.content:
        return HttpResponse(status=503)
    return JsonResponse(
        {
            "database_marker": marker,
            "revision": os.environ["MIMIR_GIT_REVISION"],
            "mode": os.environ["MIMIR_RELEASE_MODE"],
            "journey": "sign-in",
        }
    )
