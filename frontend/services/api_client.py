"""
HTTP client for the Geophysics SIP Agent backend (Agentic-systems).

The backend exposes three routes, all under the /agent prefix:

    GET  /agent/health              -> {"status": "ok"}
    GET  /agent/progress/{thread}   -> {"running": ..., "completed": [...]}
    POST /agent/query               -> ChatResponse | Error

Note that /agent/query returns an ``Error`` body with HTTP 200 rather than an
error status code (main.py catches and returns the model), so callers must
inspect the payload instead of relying on raise_for_status().

Set SIP_API_URL to override the default localhost:8200.

A module-level requests.Session is used rather than one-off requests.post calls.
The agent service runs behind an ALB with cookie-based stickiness (SIPLB) across
up to two ECS tasks, each holding its own in-memory conversation checkpoint and
review-item store. A plain requests.post sends no cookie jar, so consecutive
turns of one thread_id can land on different tasks and each looks like a fresh
conversation with no history and no prior review items. The Session persists the
Set-Cookie response and returns it on the next call, which is what stickiness
requires.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional

import requests

from config import API_BASE_URL, API_TIMEOUT

_session = requests.Session()


class AgentUnreachable(RuntimeError):
    """The backend could not be contacted at all."""


class AgentError(RuntimeError):
    """The backend answered with an Error payload."""

    def __init__(self, error: str, message: str, details: Any = None):
        super().__init__(message)
        self.error = error
        self.message = message
        self.details = details


def health() -> bool:
    """Return True when the backend answers its health probe."""
    try:
        resp = _session.get(f"{API_BASE_URL}/agent/health", timeout=5)
    except requests.RequestException:
        return False
    return resp.status_code == 200


def progress(thread_id: str) -> Optional[Dict[str, Any]]:
    """What the agent is doing right now on this thread, if it will say.

    Polled while a turn is in flight so the user sees the running tool rather
    than a static spinner. Returns None against a backend that predates the
    endpoint, or whenever the poll fails — progress reporting is a courtesy and
    must never take the turn down with it.
    """
    try:
        resp = _session.get(f"{API_BASE_URL}/agent/progress/{thread_id}", timeout=5)
    except requests.RequestException:
        return None
    if resp.status_code != 200:
        return None
    try:
        payload = resp.json()
    except ValueError:
        return None
    return payload if isinstance(payload, dict) else None


def query_agent(
    query: str,
    thread_id: str,
    expertise_level: str = "Technical",
    review_decisions: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """Send one turn to the agent and return the ``reply`` object.

    ``review_decisions`` carries human rulings on outstanding review items
    (acknowledge / dismiss), applied by the backend before the turn runs. It is
    a structural channel separate from ``query``'s prose, so a decision is
    recorded even if the model's answer never repeats it.

    Raises AgentUnreachable if the backend cannot be contacted, and AgentError
    if it answers with an Error payload.
    """
    body: Dict[str, Any] = {
        "query": query,
        "thread_id": thread_id,
        "expertise_level": expertise_level,
    }
    if review_decisions:
        body["review_decisions"] = review_decisions
    try:
        resp = _session.post(
            f"{API_BASE_URL}/agent/query", json=body, timeout=API_TIMEOUT
        )
    except requests.Timeout as exc:
        raise AgentUnreachable(
            f"The agent did not answer within {API_TIMEOUT:.0f}s. Long analyses "
            "can exceed this; raise SIP_API_TIMEOUT if it happens repeatedly."
        ) from exc
    except requests.RequestException as exc:
        raise AgentUnreachable(
            f"Could not reach the agent at {API_BASE_URL}. Check that the "
            "backend is running and SIP_API_URL is correct."
        ) from exc

    if resp.status_code >= 400:
        raise AgentError(
            error=f"{resp.status_code} {resp.reason}",
            message="The backend rejected the request.",
            details=resp.text[:2000],
        )

    payload = resp.json()

    # FastAPI serialises the Error model with HTTP 200.
    if isinstance(payload, dict) and "error" in payload and "reply" not in payload:
        raise AgentError(
            error=payload.get("error", "Unknown error"),
            message=payload.get("message", ""),
            details=payload.get("details"),
        )

    return payload.get("reply") or {}
