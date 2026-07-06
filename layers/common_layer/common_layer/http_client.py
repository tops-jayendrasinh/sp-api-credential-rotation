"""Factory for the HTTP client used to reach LWA and SP-API."""

import httpx
from httpx_retries import Retry, RetryTransport

_TIMEOUT_SECONDS = 30.0
_RETRYABLE_STATUS = [429, 500, 502, 503, 504]


def build_client() -> httpx.Client:
    """Create an httpx client that retries transient LWA/SP-API failures.

    POST is included in the retried methods because both calls we make are safe
    to repeat within Amazon's 7-day dual-secret grace window: a retried LWA token
    request simply mints another token, and a retried rotate request at worst
    triggers one extra rotation, which the grace window absorbs. Caller closes
    the client (use it as a context manager).
    """
    retry = Retry(
        total=4,
        backoff_factor=0.5,
        status_forcelist=_RETRYABLE_STATUS,
        allowed_methods=["GET", "POST"],
    )
    return httpx.Client(transport=RetryTransport(retry=retry), timeout=_TIMEOUT_SECONDS)
