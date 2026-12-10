"""Host and browser Origin enforcement on the HTTP API."""

import pytest
from httpx import ASGITransport, AsyncClient

from app.core.config import get_settings
from app.main import app


def _clear_token(monkeypatch) -> None:
    monkeypatch.delenv("CIAREN_API_TOKEN", raising=False)
    get_settings.cache_clear()


async def test_cross_site_post_refused(client, monkeypatch):
    """The attack vector: a POST from a foreign website's origin is refused."""
    _clear_token(monkeypatch)
    resp = await client.post("/api/projects", json={"name": "x"}, headers={"Origin": "https://evil.example"})
    assert resp.status_code == 403, resp.text
    assert "Cross-origin" in resp.json()["detail"]


async def test_cross_site_post_refused_behind_path_prefix(client, monkeypatch):
    _clear_token(monkeypatch)
    async with AsyncClient(
        transport=ASGITransport(app=app, root_path="/ciaren"), base_url="http://localhost/ciaren/"
    ) as prefixed:
        response = await prefixed.post(
            "api/projects", json={"name": "prefix-csrf"}, headers={"Origin": "https://untrusted.example"}
        )
        assert response.status_code == 403, response.text
        projects = await prefixed.get("api/projects")
        assert all(project["name"] != "prefix-csrf" for project in projects.json())


async def test_cross_site_plugin_enable_refused(client, monkeypatch):
    """The bodyless plugin-enable POST (a no-preflight 'simple' request) is guarded."""
    _clear_token(monkeypatch)
    resp = await client.post("/api/plugins/some.plugin/enable", headers={"Origin": "https://evil.example"})
    assert resp.status_code == 403, resp.text


async def test_dns_rebinding_origin_refused(client, monkeypatch):
    """Under DNS rebinding the page's origin is the attacker's hostname even though
    the socket reaches localhost — hostname trust must still refuse it."""
    _clear_token(monkeypatch)
    resp = await client.post(
        "/api/projects",
        json={"name": "x"},
        headers={"Origin": "http://rebind.evil.example:8000", "Host": "rebind.evil.example:8000"},
    )
    assert resp.status_code == 403, resp.text


async def test_null_origin_refused(client, monkeypatch):
    """'Origin: null' (sandboxed iframe / data: page) is not a trustable origin."""
    _clear_token(monkeypatch)
    resp = await client.post("/api/projects", json={"name": "x"}, headers={"Origin": "null"})
    assert resp.status_code == 403, resp.text


async def test_no_origin_header_allowed(client, monkeypatch):
    """Origin-less requests are non-browser clients (CLI/curl) — CSRF can't forge
    them, so they pass. This also keeps the rest of the test suite green."""
    _clear_token(monkeypatch)
    resp = await client.post("/api/projects", json={"name": "csrf-no-origin"})
    assert resp.status_code in (200, 201), resp.text


async def test_cors_origin_allowed(client, monkeypatch):
    """The configured dev-frontend origin stays allowed."""
    _clear_token(monkeypatch)
    origin = get_settings().CORS_ORIGINS[0]
    resp = await client.post("/api/projects", json={"name": "csrf-cors-origin"}, headers={"Origin": origin})
    assert resp.status_code in (200, 201), resp.text


@pytest.mark.parametrize("origin", ["http://localhost:9999", "http://127.0.0.1:8055", "https://localhost"])
async def test_local_hostname_origins_allowed(client, monkeypatch, origin):
    """Any local-hostname origin passes regardless of port — a malicious page is
    never served from the victim's own loopback (and the Vite proxy forwards an
    arbitrary-port localhost origin)."""
    _clear_token(monkeypatch)
    resp = await client.post("/api/projects", json={"name": f"csrf-{origin[-4:]}"}, headers={"Origin": origin})
    assert resp.status_code in (200, 201), resp.text


async def test_trusted_hosts_setting_allows_named_host(client, monkeypatch):
    _clear_token(monkeypatch)
    monkeypatch.setenv("CIAREN_TRUSTED_HOSTS", '["ciaren.lan"]')
    get_settings.cache_clear()
    resp = await client.post(
        "/api/projects", json={"name": "csrf-trusted-host"}, headers={"Origin": "http://ciaren.lan:8055"}
    )
    assert resp.status_code in (200, 201), resp.text


_CODESPACE_ORIGIN = "https://fuzzy-train-abc123-8055.app.github.dev"


@pytest.mark.parametrize(
    ("origin", "expected"),
    [
        (_CODESPACE_ORIGIN, 201),
        # Every codespace shares the forwarding domain, so a sibling codespace,
        # another forwarded port, or plain http must stay untrusted.
        ("https://someone-else-8055.app.github.dev", 403),
        ("https://fuzzy-train-abc123-9000.app.github.dev", 403),
        ("http://fuzzy-train-abc123-8055.app.github.dev", 403),
    ],
)
async def test_cors_origin_uses_exact_scheme_and_authority(client, monkeypatch, origin, expected):
    _clear_token(monkeypatch)
    monkeypatch.setenv("CIAREN_CORS_ORIGINS", f'["{_CODESPACE_ORIGIN}"]')
    get_settings.cache_clear()
    resp = await client.post("/api/projects", json={"name": "csrf-codespace"}, headers={"Origin": origin})
    assert resp.status_code == expected, resp.text


async def test_reads_do_not_require_a_trusted_origin(client, monkeypatch):
    """A GET to an allowed host stays available; CORS controls cross-site reads."""
    _clear_token(monkeypatch)
    resp = await client.get("/api/projects", headers={"Origin": "https://evil.example"})
    assert resp.status_code == 200, resp.text


@pytest.mark.parametrize(("method", "body"), [("GET", None), ("POST", {"name": "host-guard"})])
@pytest.mark.parametrize("host", ["untrusted.example", "other.ciaren.lan", "localhost.evil"])
async def test_api_refuses_untrusted_host_without_origin(client, monkeypatch, method, body, host):
    _clear_token(monkeypatch)
    monkeypatch.setenv("CIAREN_TRUSTED_HOSTS", '["ciaren.lan"]')
    response = await client.request(
        method,
        "/api/projects",
        headers={"Host": host},
        json=body,
    )
    assert response.status_code == 403, response.text
    assert "Host header" in response.json()["detail"]


async def test_api_ignores_forwarded_host_headers(client, monkeypatch):
    _clear_token(monkeypatch)
    response = await client.get(
        "/api/projects",
        headers={"Host": "untrusted.example", "X-Forwarded-Host": "localhost", "Forwarded": "host=localhost"},
    )
    assert response.status_code == 403, response.text


@pytest.mark.parametrize(
    "hosts",
    [
        pytest.param([], id="missing"),
        pytest.param([""], id="empty"),
        pytest.param(["localhost", "127.0.0.1"], id="duplicate"),
        pytest.param(["localhost", "localhost"], id="identical-duplicate"),
        pytest.param(["localhost,127.0.0.1"], id="folded"),
        pytest.param([" localhost"], id="whitespace"),
        pytest.param(["local\thost"], id="embedded-control"),
        pytest.param(["user@localhost"], id="userinfo"),
        pytest.param(["localhost/path"], id="path"),
        pytest.param(["localhost?key=value"], id="query"),
        pytest.param(["localhost#fragment"], id="fragment"),
        pytest.param(["localhost:"], id="empty-port"),
        pytest.param(["localhost:65536"], id="port-out-of-range"),
        pytest.param(["localhost:port"], id="non-numeric-port"),
        pytest.param(["::1"], id="unbracketed-ipv6"),
        pytest.param(["[::1]extra:8055"], id="ipv6-with-suffix"),
        pytest.param(["[localhost]"], id="bracketed-name"),
    ],
)
async def test_api_refuses_bad_host_header(client, monkeypatch, hosts):
    _clear_token(monkeypatch)
    request = client.build_request("GET", "/api/projects", headers=[("Host", host) for host in hosts])
    if not hosts:
        del request.headers["Host"]
    response = await client.send(request)
    assert response.status_code == 403, response.text
    assert "Host header" in response.json()["detail"]


@pytest.mark.parametrize("host", ["LOCALHOST", "127.0.0.1:8055", "[::1]", "[::1]:8055", "Ciaren.Lan:8055"])
async def test_api_accepts_allowed_host_header(client, monkeypatch, host):
    _clear_token(monkeypatch)
    monkeypatch.setenv("CIAREN_TRUSTED_HOSTS", '["ciaren.lan"]')
    response = await client.get("/api/projects", headers={"Host": host, "X-Forwarded-Host": "other.example"})
    assert response.status_code == 200, response.text


async def test_api_does_not_treat_cors_origin_as_trusted_host(client, monkeypatch):
    _clear_token(monkeypatch)
    monkeypatch.setenv("CIAREN_CORS_ORIGINS", '["https://frontend.example"]')
    response = await client.get(
        "/api/projects", headers={"Host": "frontend.example", "Origin": "https://frontend.example"}
    )
    assert response.status_code == 403, response.text


async def test_api_refuses_untrusted_host_behind_path_prefix(client, monkeypatch):
    _clear_token(monkeypatch)
    async with AsyncClient(
        transport=ASGITransport(app=app, root_path="/ciaren"), base_url="http://untrusted.example/ciaren/"
    ) as prefixed:
        response = await prefixed.get("api/projects")
    assert response.status_code == 403, response.text


async def test_guard_steps_aside_when_token_configured(client, monkeypatch):
    """With an API token, cross-site requests can't present it (custom headers need
    a preflight), so the token gate is the CSRF defense — the origin guard must not
    add false 403s for legit proxied clients."""
    monkeypatch.setenv("CIAREN_API_TOKEN", "s3cret-token")
    get_settings.cache_clear()
    resp = await client.post(
        "/api/projects",
        json={"name": "csrf-with-token"},
        headers={"Host": "app.example", "Origin": "https://app.example", "X-Ciaren-Token": "s3cret-token"},
    )
    assert resp.status_code in (200, 201), resp.text
    # ... while a token-less cross-site request still fails (401 from the token gate).
    resp = await client.post(
        "/api/projects", json={"name": "x"}, headers={"Host": "app.example", "Origin": "https://evil.example"}
    )
    assert resp.status_code == 401, resp.text
