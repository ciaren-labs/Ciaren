# SPDX-License-Identifier: AGPL-3.0-only
"""Optional bearer-token authentication for the REST API.

Ciaren is local-first and unauthenticated by default (safe bound to
``127.0.0.1``). Setting ``CIAREN_API_TOKEN`` turns on a single shared-secret
gate so a network-exposed instance (e.g. the Docker image, which binds
``0.0.0.0``) isn't an open door to flow execution / plugin install — both of which
reach arbitrary code execution. See SECURITY.md for the deployment posture.

The API ingress middleware checks the token before reading the request body.
CORS still applies to rejections. The token may be presented as
``Authorization: Bearer <token>`` or in the ``X-Ciaren-Token`` header, and is
compared in constant time.
"""

from __future__ import annotations

import hmac
import re

from fastapi import HTTPException, Request
from starlette._utils import get_route_path

from app.core.config import get_settings

#: Header carrying the token, as an alternative to ``Authorization: Bearer``.
API_TOKEN_HEADER = "X-Ciaren-Token"


def verify_webhook_secret(presented: str | None) -> None:
    """Reject disabled or unauthenticated triggers before body processing."""
    secret = get_settings().WEBHOOK_SECRET
    if secret is None:
        raise HTTPException(
            status_code=404,
            detail="Webhook trigger is not configured. Set CIAREN_WEBHOOK_SECRET to enable it.",
        )
    if presented is None or not hmac.compare_digest(presented.encode(), secret.encode()):
        raise HTTPException(status_code=403, detail="Invalid or missing X-Ciaren-Secret header.")


#: Non-``/api`` paths plus these exact routes are always reachable without a token:
#: health/readiness probes and the API schema/docs (needed to load the UI and to
#: let orchestrators health-check the container).
_EXEMPT_PATHS = frozenset(
    {
        "/health",
        "/ready",
        "/openapi.json",
        "/docs",
        "/docs/oauth2-redirect",
        "/redoc",
    }
)


def _is_exempt(path: str, method: str) -> bool:
    """Whether a request bypasses the API-token check.

    Exempt: CORS preflight (carries no auth header), the static web UI / SPA shell
    (everything outside ``/api/``), the health/docs endpoints, and the webhook
    surface — the trigger authenticates with its own ``X-Ciaren-Secret`` and the
    status endpoint reveals only a boolean, so an orchestrator using just the
    webhook secret keeps working.
    """
    if method == "OPTIONS":
        return True
    if not path.startswith("/api/"):
        return True
    if path in _EXEMPT_PATHS:
        return True
    # Only the status GET is part of the webhook surface; the settings router
    # also matches this path via PUT/DELETE /{key}, and those writes must stay
    # behind the token gate.
    if path == "/api/settings/webhook" and method == "GET":
        return True
    return is_webhook_trigger(path, method)


_WEBHOOK_TRIGGER = re.compile(r"/api/flows/[^/]+/trigger")


def is_webhook_trigger(path: str, method: str) -> bool:
    """Whether a request is the webhook trigger, which authenticates with its secret.

    Only ``POST`` on the exact route: any other method or a path that merely ends
    in ``/trigger`` stays behind the token gate.
    """
    return method == "POST" and _WEBHOOK_TRIGGER.fullmatch(path) is not None


def _presented_token(request: Request) -> str | None:
    """Extract the token from the Authorization bearer header or the fallback
    header. Returns None when neither is present."""
    auth = request.headers.get("Authorization", "")
    scheme, _, value = auth.partition(" ")
    if scheme.lower() == "bearer" and value.strip():
        return value.strip()
    fallback = request.headers.get(API_TOKEN_HEADER)
    return fallback.strip() if fallback and fallback.strip() else None


async def verify_api_token(request: Request) -> None:
    """Enforce the API token when one is configured.

    No-op when ``API_TOKEN`` is unset (the default local-first posture) or the
    request is exempt. Raises 401 otherwise.
    """
    token = get_settings().API_TOKEN
    if not token:
        return
    # Use the same root-relative path as Starlette routing. The URL includes
    # deployment prefixes; inner APIRoute paths can omit include_router prefixes.
    if _is_exempt(get_route_path(request.scope), request.method):
        return
    presented = _presented_token(request)
    # Compare as bytes: compare_digest raises TypeError on non-ASCII str input,
    # which would turn a malformed token into a 500 instead of a 401.
    if presented is None or not hmac.compare_digest(presented.encode(), token.encode()):
        raise HTTPException(
            status_code=401,
            detail="Missing or invalid API token.",
            headers={"WWW-Authenticate": "Bearer"},
        )
