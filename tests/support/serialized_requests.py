"""Make the browser-test server answer one request at a time."""

import threading
from collections.abc import Callable

from django.http import HttpRequest, HttpResponse


class SerializedRequestsMiddleware:
    """Guard the in-memory SQLite connection that all live-server threads share.

    Django gives every live-server thread the same connection when the test
    database is in memory, and SQLite rejects overlapping use of it with
    "bad parameter or other API misuse".
    https://docs.djangoproject.com/en/stable/topics/testing/tools/#liveservertestcase

    Example: ``MIDDLEWARE = ["tests.support.serialized_requests.SerializedRequestsMiddleware", ...]``.
    """

    _lock = threading.RLock()

    def __init__(self, get_response: Callable[[HttpRequest], HttpResponse]) -> None:
        """Keep the next handler.

        :param get_response: Next handler in the chain. Example: CommonMiddleware.
        """
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponse:
        """Handle one request while holding the process-wide lock.

        :param request: Incoming browser request. Example: GET /api/playbooks/1/graph/.
        :return: The handler's response. Example: HttpResponse(status=200).
        """
        with self._lock:
            return self.get_response(request)
