"""Exercise the deployed Django error boundary over loopback on the staging host.

Run through SSM inside the active web container only after re-resolving its
physical slot against the production CNAME. The disposable WSGI listener
uses production settings and the deployed writer without exposing a test URL.
"""

import json
import os
import sys
from threading import Thread
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from uuid import uuid4
from wsgiref.simple_server import make_server

from django.http import HttpRequest, HttpResponse
from django.test import override_settings
from django.urls import path

from mimir.operations import server_error
from mimir.wsgi import application

BREACH_COUNT = 6
handler500 = server_error


def failing_journey(request: HttpRequest) -> HttpResponse:
    """Raise one controlled exception on the isolated loopback route."""
    raise RuntimeError("labeled staging alarm exercise")


urlpatterns = [path("staging-alarm-exercise/", failing_journey)]


def run(slot: str, revision: str) -> None:
    """Require the exact deployment identity and collect six matching support IDs."""
    if (slot, revision) != (
        os.environ["MIMIR_DEPLOYMENT_ENV"],
        os.environ["MIMIR_GIT_REVISION"],
    ):
        raise ValueError("The container is outside the qualified slot or revision")
    run_id = f"oan-stage-{uuid4().hex[:12]}"
    with (
        override_settings(ROOT_URLCONF=__name__),
        make_server("127.0.0.1", 0, application) as server,
    ):
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            for sequence in range(1, BREACH_COUNT + 1):
                request_once(server.server_port, f"{run_id}-{sequence}")
        finally:
            server.shutdown()
            thread.join()
    print(
        json.dumps(
            {"probe": run_id, "count": BREACH_COUNT, "revision": revision, "slot": slot}
        )
    )


def request_once(port: int, support_id: str) -> None:
    """Verify the real 500 page handler returns the same ID in header and JSON."""
    request = Request(
        f"http://127.0.0.1:{port}/staging-alarm-exercise/",
        headers={
            "Host": "localhost",
            "X-Forwarded-Proto": "https",
            "Accept": "application/json",
            "X-Request-ID": support_id,
        },
    )
    try:
        with urlopen(request, timeout=15):
            raise RuntimeError("Expected the controlled error response")
    except HTTPError as error:
        if (
            error.code != 500
            or error.headers["X-Request-ID"] != support_id
            or json.load(error)["support_id"] != support_id
        ):
            raise RuntimeError("Unexpected error response or correlation ID") from error


if __name__ == "__main__":
    run(*sys.argv[1:])
