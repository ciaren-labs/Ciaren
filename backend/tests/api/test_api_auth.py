"""API token authentication (CIAREN_API_TOKEN), finding #1.

Unset (default) keeps the unauthenticated local-first posture; set, it gates every
/api/* request while leaving health/docs, the static UI, and the webhook (its own
secret) reachable.
"""

import pytest
from httpx import ASGITransport, AsyncClient

from app.core.config import get_settings
from app.main import app


def _set_token(monkeypatch, token: str | None) -> None:
    if token is None:
        monkeypatch.delenv("CIAREN_API_TOKEN", raising=False)
    else:
        monkeypatch.setenv("CIAREN_API_TOKEN", token)
    get_settings.cache_clear()


async def test_no_token_configured_api_is_open(client, monkeypatch):
    """Default posture: no token set, /api works unauthenticated."""
    _set_token(monkeypatch, None)
    resp = await client.get("/api/projects")
    assert resp.status_code == 200, resp.text


async def test_token_required_when_configured(client, monkeypatch):
    _set_token(monkeypatch, "s3cret-token")
    resp = await client.get("/api/projects")
    assert resp.status_code == 401, resp.text
    assert resp.headers.get("WWW-Authenticate") == "Bearer"


@pytest.mark.parametrize(
    ("token", "origin", "expected"),
    [("body-gate-token", "http://localhost:5173", 401), (None, "https://untrusted.example", 403)],
)
async def test_denied_request_does_not_read_body(client, monkeypatch, token, origin, expected):
    _set_token(monkeypatch, token)
    chunks_read = 0

    async def body():
        nonlocal chunks_read
        chunks_read += 1
        yield b'{"name":"body-gate-project"}'

    response = await client.post(
        "/api/projects", headers={"Origin": origin, "Content-Type": "application/json"}, content=body()
    )

    assert response.status_code == expected, response.text
    assert chunks_read == 0
    if expected == 401:
        assert response.headers["WWW-Authenticate"] == "Bearer"
        assert response.headers["Access-Control-Allow-Origin"] == origin


@pytest.mark.parametrize(("secret", "expected"), [(None, 404), ("webhook-test-secret", 403)])
async def test_denied_webhook_does_not_read_body(client, monkeypatch, secret, expected):
    if secret is None:
        monkeypatch.delenv("CIAREN_WEBHOOK_SECRET", raising=False)
    else:
        monkeypatch.setenv("CIAREN_WEBHOOK_SECRET", secret)
    get_settings.cache_clear()
    chunks_read = 0

    async def body():
        nonlocal chunks_read
        chunks_read += 1
        yield b"{}"

    response = await client.post(
        "/api/flows/body-gate/trigger", content=body(), headers={"Content-Type": "application/json"}
    )
    assert response.status_code == expected
    assert chunks_read == 0


@pytest.mark.parametrize(("content_length", "expected_reads"), [(None, 3), ("512", 3), ("2097152", 0)])
async def test_api_request_body_limit_counts_multipart_bytes(client, monkeypatch, content_length, expected_reads):
    from starlette import formparsers

    spooled_files = []
    create_spooled_file = formparsers.SpooledTemporaryFile

    def tracked_file(*args, **kwargs):
        temporary = create_spooled_file(*args, **kwargs)
        spooled_files.append(temporary)
        return temporary

    monkeypatch.setattr(formparsers, "SpooledTemporaryFile", tracked_file)
    _set_token(monkeypatch, "body-gate-token")
    monkeypatch.setenv("CIAREN_MAX_UPLOAD_SIZE_MB", "1")
    headers = {
        "Authorization": "Bearer body-gate-token",
        "Content-Type": "multipart/form-data; boundary=test-boundary",
        "Origin": "http://localhost:5173",
    }
    if content_length is not None:
        headers["Content-Length"] = content_length
    chunks_read = 0

    async def body():
        nonlocal chunks_read
        first = (
            b'--test-boundary\r\nContent-Disposition: form-data; name="file"; filename="sample.csv"\r\n\r\n'
            b'a\n1\n\r\n--test-boundary\r\nContent-Disposition: form-data; name="extra"; filename="extra.dat"\r\n\r\n'
        )
        data = b"a" * (512 * 1024)
        for chunk in (first + data, data, data, b"\r\n--test-boundary--\r\n"):
            chunks_read += 1
            yield chunk

    response = await client.post("/api/datasets/upload", headers=headers, content=body())

    assert response.status_code == 413, response.text
    assert chunks_read == expected_reads
    if expected_reads:
        assert spooled_files
        assert all(temporary.closed for temporary in spooled_files)
    assert response.headers["Access-Control-Allow-Origin"] == headers["Origin"]


@pytest.mark.parametrize("root_path", ["/ciaren", "/api/proxy"])
async def test_token_required_behind_path_prefix(client, monkeypatch, root_path):
    _set_token(monkeypatch, "test-prefix-token")
    async with AsyncClient(
        transport=ASGITransport(app=app, root_path=root_path), base_url=f"http://test{root_path}/"
    ) as prefixed:
        denied = await prefixed.get("api/projects")
        assert denied.status_code == 401, denied.text
        allowed = await prefixed.get("api/projects", headers={"Authorization": "Bearer test-prefix-token"})
        assert allowed.status_code == 200, allowed.text
        status = await prefixed.get("api/settings/webhook")
        assert status.status_code == 200, status.text


async def test_bearer_token_accepted(client, monkeypatch):
    _set_token(monkeypatch, "s3cret-token")
    resp = await client.get("/api/projects", headers={"Authorization": "Bearer s3cret-token"})
    assert resp.status_code == 200, resp.text


async def test_x_ciaren_token_header_accepted(client, monkeypatch):
    _set_token(monkeypatch, "s3cret-token")
    resp = await client.get("/api/projects", headers={"X-Ciaren-Token": "s3cret-token"})
    assert resp.status_code == 200, resp.text


async def test_wrong_token_rejected(client, monkeypatch):
    _set_token(monkeypatch, "s3cret-token")
    resp = await client.get("/api/projects", headers={"Authorization": "Bearer nope"})
    assert resp.status_code == 401, resp.text


@pytest.mark.parametrize("path", ["/health", "/openapi.json"])
async def test_health_and_docs_exempt(client, monkeypatch, path):
    _set_token(monkeypatch, "s3cret-token")
    resp = await client.get(path)
    assert resp.status_code == 200, resp.text


async def test_non_ascii_token_rejected_not_500(client, monkeypatch):
    """A malformed (non-ASCII) presented token must yield 401, not a TypeError
    from hmac.compare_digest (which rejects non-ASCII str input)."""
    _set_token(monkeypatch, "s3cret-token")
    # Sent as latin-1 bytes: that's what Starlette decodes raw header bytes as.
    resp = await client.get("/api/projects", headers={b"X-Ciaren-Token": "sécrét".encode("latin-1")})
    assert resp.status_code == 401, resp.text


async def test_lowercase_bearer_scheme_accepted(client, monkeypatch):
    _set_token(monkeypatch, "s3cret-token")
    resp = await client.get("/api/projects", headers={"Authorization": "bearer s3cret-token"})
    assert resp.status_code == 200, resp.text


async def test_empty_bearer_falls_back_to_header(client, monkeypatch):
    """An empty Authorization value must not shadow a valid X-Ciaren-Token."""
    _set_token(monkeypatch, "s3cret-token")
    resp = await client.get(
        "/api/projects",
        headers={"Authorization": "Bearer ", "X-Ciaren-Token": "s3cret-token"},
    )
    assert resp.status_code == 200, resp.text


async def test_whitespace_only_fallback_header_rejected(client, monkeypatch):
    _set_token(monkeypatch, "s3cret-token")
    resp = await client.get("/api/projects", headers={"X-Ciaren-Token": "   "})
    assert resp.status_code == 401, resp.text


async def test_cors_preflight_allows_token_header(client, monkeypatch):
    """A cross-origin browser client authenticating with X-Ciaren-Token needs the
    header allowed in the CORS preflight response."""
    _set_token(monkeypatch, "s3cret-token")
    resp = await client.options(
        "/api/projects",
        headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "GET",
            "Access-Control-Request-Headers": "x-ciaren-token",
        },
    )
    assert resp.status_code == 200, resp.text
    allowed = resp.headers.get("Access-Control-Allow-Headers", "").lower()
    assert "x-ciaren-token" in allowed


async def test_webhook_status_get_stays_exempt(client, monkeypatch):
    """GET /api/settings/webhook (boolean status) stays reachable without the
    API token — orchestrators holding only the webhook secret rely on it."""
    _set_token(monkeypatch, "s3cret-token")
    resp = await client.get("/api/settings/webhook")
    assert resp.status_code == 200, resp.text
    assert set(resp.json()) == {"configured"}


@pytest.mark.parametrize("method", ["PUT", "DELETE"])
async def test_webhook_settings_writes_require_token(client, monkeypatch, method):
    """PUT/DELETE /api/settings/webhook route to the settings router's
    update/reset handlers (key="webhook"); the GET-only webhook exemption must
    not let them bypass the token gate. 401 specifically — not the 404 the
    unknown settings key would otherwise produce — proves auth fires first."""
    _set_token(monkeypatch, "s3cret-token")
    resp = await client.request(method, "/api/settings/webhook", json={"value": "x"})
    assert resp.status_code == 401, resp.text
    assert resp.headers.get("WWW-Authenticate") == "Bearer"


async def test_webhook_trigger_not_blocked_by_api_token(client, monkeypatch):
    """The webhook authenticates with its own X-Ciaren-Secret, so the API token
    must not shadow it. With no webhook secret configured the trigger returns 404
    (disabled) — crucially NOT 401."""
    _set_token(monkeypatch, "s3cret-token")
    monkeypatch.delenv("CIAREN_WEBHOOK_SECRET", raising=False)
    get_settings.cache_clear()
    resp = await client.post("/api/flows/some-id/trigger")
    assert resp.status_code == 404, resp.text
    assert resp.status_code != 401


@pytest.mark.parametrize(
    "method,path",
    [
        ("GET", "/api/flows/some-id/trigger"),
        ("DELETE", "/api/flows/some-id/trigger"),
        ("POST", "/api/flows/trigger"),
        ("POST", "/api/flows/some-id/runs/trigger"),
    ],
)
async def test_only_the_exact_webhook_post_skips_the_api_token(client, monkeypatch, method, path):
    """The token exemption covers POST on the trigger route only, not any method
    or any path that merely ends in /trigger."""
    _set_token(monkeypatch, "s3cret-token")
    resp = await client.request(method, path)
    assert resp.status_code == 401, resp.text
