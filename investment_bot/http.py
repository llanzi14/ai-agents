"""Tiny HTTP helper with sane defaults, retries, and a required User-Agent.

SEC EDGAR rejects requests without a descriptive User-Agent that includes a
contact, so we centralize header handling here. Uses ``requests`` if present
and falls back to stdlib ``urllib`` so the package has no hard dependency for
basic operation.
"""

from __future__ import annotations

import json as _json
import time
import urllib.error
import urllib.request
from typing import Any, Optional

try:  # optional, nicer ergonomics if installed
    import requests  # type: ignore
except Exception:  # pragma: no cover - exercised only when requests missing
    requests = None  # type: ignore

DEFAULT_TIMEOUT = 30


class HttpError(Exception):
    pass


def get(
    url: str,
    user_agent: str,
    *,
    accept: str = "application/json",
    timeout: int = DEFAULT_TIMEOUT,
    retries: int = 3,
) -> bytes:
    """GET ``url`` and return the raw response body, retrying transient errors."""
    headers = {"User-Agent": user_agent, "Accept": accept}
    last_err: Optional[Exception] = None
    for attempt in range(retries):
        try:
            if requests is not None:
                resp = requests.get(url, headers=headers, timeout=timeout)
                if resp.status_code >= 400:
                    raise HttpError(f"{resp.status_code} for {url}")
                return resp.content
            req = urllib.request.Request(url, headers=headers)
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return resp.read()
        except Exception as err:  # noqa: BLE001 - retry on anything transient
            last_err = err
            if attempt < retries - 1:
                time.sleep(2 ** attempt)  # 1s, 2s backoff
    raise HttpError(f"failed to GET {url}: {last_err}")


def get_json(url: str, user_agent: str, **kwargs: Any) -> Any:
    return _json.loads(get(url, user_agent, **kwargs))
