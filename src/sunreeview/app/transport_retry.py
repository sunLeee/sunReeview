"""What both transports share: the retry rule of contract 9.3 and two small wire helpers.

``RelayTransport`` (``sync_transport.py``) and ``ForkPrTransport`` (``gh_transport.py``) retry
the same way: wait and try again when the answer is throttled or missing. Only the test for
"throttled" differs (GitHub also throttles with a 403), so it is an argument. The rule lives here
once so that a change (a cap, one more status) reaches both.

Only the standard library is used.
"""

from __future__ import annotations

import json
import random
from collections.abc import Callable
from typing import Any

from sunreeview.app.devflow import HttpResponse, NetworkError

__all__ = ["MAX_RETRIES", "RETRY_AFTER_CAP_S", "call_with_retry", "error_dict", "json_bytes"]

MAX_RETRIES = 5
"""Retries after the first try (9.3: 1, 2, 4, 8, 16 seconds with +-50% jitter)."""
RETRY_AFTER_CAP_S = 300.0


def error_dict(code: str, detail: str, **extra: Any) -> dict[str, Any]:
    """The error shape that ends up in ``result['error']``."""
    return {"code": code, "detail": detail, **extra}


def json_bytes(body: Any) -> bytes:
    """The compact UTF-8 JSON of a request body."""
    return json.dumps(body, ensure_ascii=False, separators=(",", ":")).encode("utf-8")


def retry_delay(attempt: int, response: HttpResponse | None, rng: random.Random) -> float:
    """Seconds to wait: the ``Retry-After`` of the answer (capped), else 2**attempt with jitter."""
    if response is not None:
        wait = response.headers.get("retry-after", "").strip()
        if wait.isdigit():
            return min(float(wait), RETRY_AFTER_CAP_S)
    return float(2**attempt) * rng.uniform(0.5, 1.5)


def call_with_retry(
    send: Callable[[], HttpResponse],
    is_throttle: Callable[[HttpResponse], bool],
    sleep: Callable[[float], None],
    rng: random.Random,
    give_up: Callable[[int | None], Exception],
) -> HttpResponse:
    """Call ``send`` until the answer is not throttled.

    After the last try ``give_up(status)`` is raised. ``status`` is that of the last answer, or
    ``None`` when there was none (``NetworkError``).
    """
    response: HttpResponse | None = None
    for attempt in range(MAX_RETRIES + 1):
        try:
            response = send()
        except NetworkError:
            response = None
        if response is not None and not is_throttle(response):
            return response
        if attempt < MAX_RETRIES:
            sleep(retry_delay(attempt, response, rng))
    raise give_up(response.status if response is not None else None)
