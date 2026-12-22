"""The one gate every request to a language or decision model passes through.

Policy: a model on this machine (loopback) is always reachable; anything else needs
FINAI_AI_EXTERNAL=1. The check happens here, at the point where bytes would leave, so it holds for
every agent (Supervisor, Investigator, Case Partner, Copilot, customer chat, Communication,
assignment, reports) no matter which prompt, route or screen asked. No model client may open its
own connection: `tests/security/test_model_egress.py` fails if one does.

One process has one policy. `create_app` binds it to its settings; before that (or in a bare
script) it is read from the environment, and the default is deny.
"""

from __future__ import annotations

import ipaddress
import os
from collections.abc import Callable
from urllib.parse import urlsplit

import httpx


class ExternalBlocked(Exception):
    """External AI is switched off; nothing was sent."""


def _from_env() -> bool:
    return os.environ.get("FINAI_AI_EXTERNAL") == "1"


_policy: Callable[[], bool] = _from_env


def bind_policy(allowed: Callable[[], bool]) -> None:
    global _policy
    _policy = allowed


def external_allowed() -> bool:
    return bool(_policy())


def is_local(url: str) -> bool:
    """Loopback only. Look-alikes (`localhost.evil.com`, `localhost@evil.com`) are not local."""
    try:
        parts = urlsplit(url)
        if parts.scheme not in ("http", "https") or "@" in parts.netloc:
            return False
        host = (parts.hostname or "").lower()
        return host == "localhost" or ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def _free_tier_with_real_data(url: str) -> bool:
    """Google's free Gemini tier may use prompts to improve its products and have people read
    them, so it is for synthetic data only. A billed project must say so explicitly."""
    return (
        urlsplit(url).hostname == "generativelanguage.googleapis.com"
        and os.environ.get("FINAI_REAL_KYC_ALLOWED") == "1"
        and os.environ.get("FINAI_GEMINI_BILLED") != "1"
    )


def client(url: str, timeout: float) -> httpx.Client:
    """A local model is never routed through an environment proxy."""
    return httpx.Client(timeout=timeout, trust_env=not is_local(url))


def send(http: httpx.Client, method: str, url: str, **kwargs) -> httpx.Response:
    if getattr(http, "offline_mock", False) and isinstance(http._transport, httpx.MockTransport):
        return http.request(method, url, **kwargs)  # the evaluation mock cannot send anything
    if not is_local(url) and not external_allowed():
        raise ExternalBlocked("external AI processing is not allowed")
    if not is_local(url) and _free_tier_with_real_data(url):
        raise ExternalBlocked("real customer data may not be sent to a free model tier")
    # a redirect must never carry a local request off the machine
    return http.request(method, url, follow_redirects=False, **kwargs)
