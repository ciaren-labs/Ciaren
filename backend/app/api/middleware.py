# SPDX-License-Identifier: AGPL-3.0-only
"""HTTP middleware wiring (API ingress guards, CORS, gzip, security headers).

Register on the app with :func:`register_middleware`. Kept out of ``app.main`` so
the middleware stack is described in one readable place.
"""

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.exception_handlers import http_exception_handler
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from starlette._utils import get_route_path
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core.auth import is_webhook_trigger, verify_api_token, verify_webhook_secret
from app.core.config import get_settings
from app.core.csrf import verify_browser_request

_MULTIPART_OVERHEAD_BYTES = 64 * 1024
_PAYLOAD_TOO_LARGE = "Request body exceeds the maximum upload size."


class _RequestBodyTooLarge(HTTPException, OSError):
    """Keep the 413 through FastAPI and trigger Starlette's multipart file cleanup."""

    def __init__(self) -> None:
        super().__init__(413, _PAYLOAD_TOO_LARGE)


class APIIngressMiddleware:
    """Check API headers before FastAPI reads the body, then bound body bytes."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or not get_route_path(scope).startswith("/api/"):
            await self.app(scope, receive, send)
            return

        request = Request(scope)
        try:
            await verify_api_token(request)
            verify_browser_request(request)
            route_path = get_route_path(scope)
            if is_webhook_trigger(route_path, request.method):
                verify_webhook_secret(request.headers.get("X-Ciaren-Secret"))
            limit = get_settings().max_upload_bytes
            if request.headers.get("Content-Type", "").partition(";")[0].strip().lower() == "multipart/form-data":
                limit += _MULTIPART_OVERHEAD_BYTES
            content_length = request.headers.get("Content-Length", "").lstrip("0")
            if (
                content_length.isascii()
                and content_length.isdecimal()
                and (len(content_length) > len(str(limit)) or int(content_length) > limit)
            ):
                raise HTTPException(413, _PAYLOAD_TOO_LARGE)
        except HTTPException as exc:
            response = await http_exception_handler(request, exc)
            await response(scope, receive, send)
            return

        bytes_read = 0

        async def receive_limited() -> Message:
            nonlocal bytes_read
            message = await receive()
            if message["type"] == "http.request":
                bytes_read += len(message.get("body", b""))
                if bytes_read > limit:
                    raise _RequestBodyTooLarge()
            return message

        await self.app(scope, receive_limited, send)


def register_middleware(app: FastAPI, settings: object) -> None:
    from app.api.assistant_limit import AssistantBodyLimit

    # Added first, so it runs inside the ingress guard: auth, origin and the
    # global body limit are checked before the assistant body is buffered.
    app.add_middleware(AssistantBodyLimit)
    # The outer CORS middleware also covers responses rejected at ingress.
    app.add_middleware(APIIngressMiddleware)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=getattr(settings, "CORS_ORIGINS", []),
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Content-Type", "Authorization", "Accept", "X-Ciaren-Secret", "X-Ciaren-Token"],
    )
    # Compress responses (the served JS/CSS bundle and large JSON payloads).
    app.add_middleware(GZipMiddleware, minimum_size=1024)

    @app.middleware("http")
    async def add_security_headers(request: Request, call_next: object) -> Response:
        response: Response = await call_next(request)  # type: ignore[operator]
        if request.url.path.startswith("/api/assistant/"):
            response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        return response
