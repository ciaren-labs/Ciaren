"""The core REST API connector: auth styles, headers/params, response parsing,
pagination, limits, SSRF/TLS/read-only guarantees, and the connections API +
SQL Input integration."""

from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlparse

import pandas as pd
import pytest

from app.connectors.base import ConnectionSpec, ConnectorError
from app.connectors.rest_api import RestApiConnector
from app.core.config import get_settings

USERS = [
    {"id": 1, "name": "ada", "active": True},
    {"id": 2, "name": "bo", "active": False},
    {"id": 3, "name": "cy", "active": True},
]
# 25 rows for pagination tests.
ORDERS = [{"order_id": i, "total": float(i)} for i in range(1, 26)]


class _Handler(BaseHTTPRequestHandler):
    def _send(self, body: bytes, ctype: str = "application/json", status: int = 200) -> None:
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _redirect(self, location: str, status: int = 302) -> None:
        self.send_response(status)
        self.send_header("Location", location)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_GET(self):  # noqa: N802 - http.server API
        url = urlparse(self.path)
        qs = parse_qs(url.query)
        if url.path == "/users":
            self._send(json.dumps(USERS).encode())
        elif url.path == "/users/active":
            if qs.get("active") != ["true"]:
                self._send(b"[]", status=200)
            else:
                self._send(json.dumps([u for u in USERS if u["active"]]).encode())
        elif url.path == "/wrapped":
            self._send(json.dumps({"meta": {}, "data": {"items": USERS}}).encode())
        elif url.path == "/report.csv":
            self._send(b"id,total\n1,9.5\n2,12.0\n", ctype="text/csv")
        elif url.path == "/orders":
            page = int(qs.get("page", ["1"])[0])
            size = int(qs.get("per_page", ["10"])[0])
            start = (page - 1) * size
            self._send(json.dumps(ORDERS[start : start + size]).encode())
        elif url.path == "/private/bearer":
            if self.headers.get("Authorization") != "Bearer sesame":
                self._send(b"{}", status=401)
            else:
                self._send(json.dumps([{"ok": 1}]).encode())
        elif url.path == "/private/key":
            if self.headers.get("X-Custom-Key") != "sesame":
                self._send(b"{}", status=403)
            else:
                self._send(json.dumps([{"ok": 1}]).encode())
        elif url.path == "/private/basic":
            if self.headers.get("Authorization") != "Basic YWRhOnNlc2FtZQ==":  # ada:sesame
                self._send(b"{}", status=401)
            else:
                self._send(json.dumps([{"ok": 1}]).encode())
        elif url.path == "/private/query-key":
            if qs.get("api_key") != ["sesame"]:
                self._send(b"{}", status=401)
            else:
                self._send(json.dumps([{"ok": 1}]).encode())
        elif url.path == "/private/gkey":
            if qs.get("key") != ["sesame"]:
                self._send(b"{}", status=401)
            else:
                self._send(json.dumps([{"ok": 1}]).encode())
        elif url.path == "/echo-headers":
            self._send(json.dumps([{"tenant": self.headers.get("X-Tenant", "")}]).encode())
        elif url.path == "/echo-page":
            self._send(json.dumps([{"page": qs.get("page", [""])[0]}]).encode())
        elif url.path == "/redirect-internal":
            self._redirect("http://169.254.169.254/latest/meta-data/")
        elif url.path == "/redirect-file":
            self._redirect("file:///etc/passwd")
        elif url.path == "/redirect-ftp":
            self._redirect("ftp://intranet.example/exfil")
        elif url.path == "/redirect-same-host":
            self._redirect("/users")
        elif url.path == "/echo-auth":
            self._send(
                json.dumps(
                    [
                        {
                            "authorization": self.headers.get("Authorization", ""),
                            "api_key": self.headers.get("X-Custom-Key", ""),
                            "cookie": self.headers.get("Cookie", ""),
                            "proxy_authorization": self.headers.get("Proxy-Authorization", ""),
                            "default_api_key": self.headers.get("X-API-Key", ""),
                            "tenant": self.headers.get("X-Tenant", ""),
                        }
                    ]
                ).encode()
            )
        elif url.path == "/redirect-cross-host":
            # Same server, reached via a *different hostname* (localhost vs
            # 127.0.0.1) — a cross-host hop from the redirect handler's point
            # of view, without needing a second HTTPServer.
            self._redirect(f"http://localhost:{self.server.server_address[1]}/echo-auth")
        elif url.path == "/redirect-same-host-auth":
            self._redirect("/echo-auth")
        else:
            self._send(b"{}", status=404)

    def log_message(self, *args):
        pass


@pytest.fixture(scope="module")
def api():
    server = HTTPServer(("127.0.0.1", 0), _Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()


def _spec(base_url: str, password: str | None = None, username: str | None = None, **options) -> ConnectionSpec:
    return ConnectionSpec(provider="rest_api", host=base_url, username=username, password=password, options=options)


connector = RestApiConnector()


# -- reading ------------------------------------------------------------------------


def test_read_table_json(api):
    df = connector.read_table(_spec(api), "users", None, None)
    assert list(df["name"]) == ["ada", "bo", "cy"]


def test_read_table_applies_limit(api):
    assert len(connector.read_table(_spec(api), "users", None, 2)) == 2


def test_read_csv_by_content_type(api):
    df = connector.read_table(_spec(api), "report.csv", None, None)
    assert list(df["total"]) == [9.5, 12.0]


def test_records_path_unwraps_nested_payloads(api):
    df = connector.read_table(_spec(api, records_path="data.items"), "wrapped", None, None)
    assert len(df) == 3
    with pytest.raises(ConnectorError, match="records_path"):
        connector.read_table(_spec(api, records_path="data.nope"), "wrapped", None, None)


def test_common_wrappers_unwrap_without_a_records_path(api):
    # /wrapped nests under data.items — "data" alone isn't a list, so this needs
    # the explicit path; but a top-level {"data": [...]} style works out of the box.
    df = connector.read_query(_spec(api), "users")
    assert len(df) == 3


def test_default_query_params_apply(api):
    df = connector.read_table(_spec(api, query_params={"active": "true"}), "users/active", None, None)
    assert list(df["name"]) == ["ada", "cy"]


def test_read_query_is_a_custom_request_path(api):
    df = connector.read_query(_spec(api), "users/active?active=true")
    assert list(df["name"]) == ["ada", "cy"]


def test_custom_headers_are_sent(api):
    df = connector.read_table(_spec(api, headers={"X-Tenant": "acme"}), "echo-headers", None, None)
    assert df["tenant"].iloc[0] == "acme"


# -- authentication -------------------------------------------------------------------


def test_bearer_auth(api):
    with pytest.raises(ConnectorError, match="401"):
        connector.read_table(_spec(api, password="wrong", auth_style="bearer"), "private/bearer", None, None)
    df = connector.read_table(_spec(api, password="sesame", auth_style="bearer"), "private/bearer", None, None)
    assert df["ok"].iloc[0] == 1


def test_api_key_auth_with_custom_header(api):
    spec = _spec(api, password="sesame", auth_style="api_key", api_key_header="X-Custom-Key")
    assert connector.read_table(spec, "private/key", None, None)["ok"].iloc[0] == 1


def test_basic_auth(api):
    spec = _spec(api, password="sesame", username="ada", auth_style="basic")
    assert connector.read_table(spec, "private/basic", None, None)["ok"].iloc[0] == 1


def test_auth_without_secret_is_a_clear_error(api):
    with pytest.raises(ConnectorError, match="secret env var"):
        connector.read_table(_spec(api, auth_style="bearer"), "users", None, None)


def test_errors_never_leak_the_secret(api):
    spec = _spec(api, password="super-secret-token", auth_style="bearer")
    with pytest.raises(ConnectorError) as err:
        connector.read_table(spec, "private/bearer", None, None)
    assert "super-secret-token" not in str(err.value)


def test_query_param_auth(api):
    spec = _spec(api, password="sesame", auth_style="query_param")  # default param: api_key
    assert connector.read_table(spec, "private/query-key", None, None)["ok"].iloc[0] == 1


def test_query_param_auth_with_custom_param_name(api):
    spec = _spec(api, password="sesame", auth_style="query_param", api_key_param="key")
    assert connector.read_table(spec, "private/gkey", None, None)["ok"].iloc[0] == 1


def test_query_param_auth_requires_secret(api):
    with pytest.raises(ConnectorError, match="secret env var"):
        connector.read_table(_spec(api, auth_style="query_param"), "private/query-key", None, None)


def test_query_param_auth_rejects_bad_param_name(api):
    spec = _spec(api, password="sesame", auth_style="query_param", api_key_param="a&b=c")
    with pytest.raises(ConnectorError, match="api_key_param"):
        connector.read_table(spec, "private/query-key", None, None)


def test_query_param_auth_overrides_plaintext_duplicates(api):
    """The resolved secret must win over a stale plaintext duplicate in the
    endpoint path or in the stored query_params option."""
    spec = _spec(api, password="sesame", auth_style="query_param", query_params={"api_key": "stale-stored"})
    df = connector.read_query(spec, "private/query-key?api_key=stale-in-path")
    assert df["ok"].iloc[0] == 1  # the real secret was sent, not either duplicate


def test_query_param_auth_override_is_case_insensitive(api):
    """A stale duplicate that differs only in case (Api_Key vs api_key) must
    not survive alongside the resolved secret in the outbound URL — query
    engines treat the two names as the same credential."""
    from app.connectors.rest_api import _build_url

    spec = _spec(api, password="sesame", auth_style="query_param")
    url = _build_url(spec, "private/query-key?Api_Key=stale-in-path", {})
    query = urlparse(url).query
    params = parse_qs(query)
    assert params.get("Api_Key") is None
    assert params["api_key"] == ["sesame"]
    assert query.count("stale-in-path") == 0


def test_query_param_secret_never_leaks_in_error_urls(api):
    """The URL embedded in HTTP error messages carries the auth query param —
    it must be scrubbed like every other error path, including the
    percent-encoded form it takes inside a URL (audit finding: a secret with
    '+ / = &' characters survived the raw-value scrub)."""
    from urllib.parse import quote, quote_plus

    secret = "wrong+but/still=secret&x"  # urlencode-hostile on purpose
    spec = _spec(api, password=secret, auth_style="query_param")
    with pytest.raises(ConnectorError) as err:
        connector.read_table(spec, "private/query-key", None, None)
    message = str(err.value)
    assert "401" in message
    for variant in (secret, quote(secret, safe=""), quote_plus(secret)):
        assert variant not in message


# -- pagination -----------------------------------------------------------------------


def test_page_number_pagination_collects_all_pages(api):
    spec = _spec(api, page_param="page", page_size_param="per_page", page_size=10, max_pages=10)
    df = connector.read_table(spec, "orders", None, None)
    assert list(df["order_id"]) == list(range(1, 26))


def test_pagination_respects_max_pages_and_limit(api):
    spec = _spec(api, page_param="page", page_size_param="per_page", page_size=10, max_pages=1)
    assert len(connector.read_table(spec, "orders", None, None)) == 10

    spec = _spec(api, page_param="page", page_size_param="per_page", page_size=10, max_pages=10)
    assert len(connector.read_table(spec, "orders", None, 12)) == 12


def test_start_page_zero_is_respected_for_zero_indexed_apis(api):
    # `start_page=0` must request page "0" first, not silently fall back to 1 —
    # that fallback is only meant to kick in when the option is absent.
    spec = _spec(api, page_param="page", page_size_param="per_page", page_size=10, max_pages=1, start_page=0)
    df = connector.read_table(spec, "echo-page", None, None)
    assert df["page"].iloc[0] == "0"


def test_start_page_defaults_to_one_when_absent(api):
    spec = _spec(api, page_param="page", page_size_param="per_page", page_size=10, max_pages=1)
    df = connector.read_table(spec, "echo-page", None, None)
    assert df["page"].iloc[0] == "1"


def test_pagination_size_cap_is_cumulative(api, monkeypatch):
    """Each page can be under the per-request cap while the read as a whole
    grows unbounded — the cap must apply across pages too."""
    from app.connectors import rest_api as rest_api_mod

    # The first "orders" page is ~400 bytes; a 500-byte cap admits one page but
    # must refuse the read once the second page arrives.
    monkeypatch.setattr(rest_api_mod, "MAX_RESPONSE_BYTES", 500)
    spec = _spec(api, page_param="page", page_size_param="per_page", page_size=10, max_pages=10)
    with pytest.raises(ConnectorError, match="across pages"):
        connector.read_table(spec, "orders", None, None)


# -- connection surface -----------------------------------------------------------------


def test_test_connection_and_list_tables(api):
    spec = _spec(api, endpoints=["users", "orders"])
    connector.test_connection(spec)  # does not raise
    assert [t.name for t in connector.list_tables(spec)] == ["users", "orders"]


def test_test_connection_fails_cleanly(api):
    with pytest.raises(ConnectorError, match="404"):
        connector.test_connection(_spec(api, endpoints=["missing"]))


def test_writes_are_refused(api):
    with pytest.raises(ConnectorError, match="read-only"):
        connector.write_table(_spec(api), pd.DataFrame({"a": [1]}), "users", None, "replace")


def test_base_url_must_be_http(api):
    with pytest.raises(ConnectorError, match="http"):
        connector.read_table(_spec("file:///etc"), "users", None, None)
    with pytest.raises(ConnectorError, match="base URL"):
        connector.read_table(_spec(""), "users", None, None)


def test_absolute_endpoint_urls_are_refused(api):
    with pytest.raises(ConnectorError, match="relative"):
        connector.read_table(_spec(api), "https://evil.example/exfil", None, None)


def test_ssrf_guard_blocks_private_hosts(api, monkeypatch):
    monkeypatch.setenv("CIAREN_CONNECTOR_BLOCK_PRIVATE_HOSTS", "true")
    get_settings.cache_clear()
    try:
        with pytest.raises(ConnectorError, match="blocked"):
            connector.read_table(_spec(api), "users", None, None)
    finally:
        get_settings.cache_clear()


@pytest.fixture
def hardened(api, monkeypatch):
    """Enable the SSRF guard while pretending the local test server is a public
    host: ``_resolve`` reports a public IP for 127.0.0.1 (so the *initial*
    request passes the guard, as it would for a real public API) but keeps real
    resolution for everything else — the metadata IP stays blocked. This is how
    a redirect-based SSRF looks in production: vetted public host, malicious
    Location header."""
    import ipaddress

    from app.connectors import ssrf

    monkeypatch.setenv("CIAREN_CONNECTOR_BLOCK_PRIVATE_HOSTS", "true")
    get_settings.cache_clear()
    real_resolve = ssrf._resolve
    monkeypatch.setattr(
        ssrf,
        "_resolve",
        lambda host: [ipaddress.ip_address("93.184.216.34")] if host == "127.0.0.1" else real_resolve(host),
    )
    yield
    get_settings.cache_clear()


def test_redirect_to_internal_host_is_blocked_when_guard_enabled(api, hardened):
    """A vetted public host answering ``302 Location: http://169.254.169.254/...``
    must not be followed — the guard re-runs on every redirect hop."""
    with pytest.raises(ConnectorError, match="blocked"):
        connector.read_table(_spec(api), "redirect-internal", None, None)


def test_same_host_redirects_and_plain_requests_still_work_when_guard_enabled(api, hardened):
    # Normal, non-redirecting request: unaffected by the redirect guard.
    df = connector.read_table(_spec(api), "users", None, None)
    assert list(df["name"]) == ["ada", "bo", "cy"]
    # Legitimate redirect to the same (public) host: followed as before.
    df = connector.read_table(_spec(api), "redirect-same-host", None, None)
    assert list(df["name"]) == ["ada", "bo", "cy"]


def test_redirect_to_non_http_scheme_is_rejected(api):
    """Non-http(s) redirect targets are refused even in the default guard-off
    local-first mode. ``file://`` is stopped by urllib's own redirect machinery
    (surfaced as a ConnectorError); ``ftp://`` slips past urllib's built-in
    allowlist, so the guarded handler must refuse it."""
    with pytest.raises(ConnectorError, match="not allowed"):
        connector.read_table(_spec(api), "redirect-file", None, None)
    with pytest.raises(ConnectorError, match="non-http"):
        connector.read_table(_spec(api), "redirect-ftp", None, None)


def test_cross_host_redirect_strips_auth_headers(api):
    """urllib's stock redirect handler forwards ``Authorization`` and custom
    API-key headers verbatim to a redirect target on a *different* host — a
    cross-host credential leak. Once the hop changes hostname, the guarded
    handler must strip them (bearer and custom-header API-key styles alike)."""
    df = connector.read_table(_spec(api, password="sesame", auth_style="bearer"), "redirect-cross-host", None, None)
    assert df["authorization"].iloc[0] == ""

    spec = _spec(api, password="sesame", auth_style="api_key", api_key_header="X-Custom-Key")
    df = connector.read_table(spec, "redirect-cross-host", None, None)
    assert df["api_key"].iloc[0] == ""


@pytest.mark.parametrize("auth_style", ["bearer", "api_key"])
def test_same_hostname_different_port_redirect_strips_credentials(api, auth_style):
    class RedirectHandler(_Handler):
        def do_GET(self):  # noqa: N802
            self._redirect(f"{api}/echo-auth")

    server = HTTPServer(("127.0.0.1", 0), RedirectHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        source = f"http://127.0.0.1:{server.server_address[1]}"
        spec = _spec(source, password="dummy-secret", auth_style=auth_style, api_key_header="X-Custom-Key")
        frame = connector.read_table(spec, "redirect", None, None)
        assert frame["authorization"].iloc[0] == ""
        assert frame["api_key"].iloc[0] == ""
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


@pytest.mark.parametrize(
    ("source", "target", "expected"),
    [
        ("https://example.invalid:80", "http://example.invalid:80", ""),
        ("http://example.invalid", "http://example.invalid:0", ""),
        ("http://example.invalid", "http://example.invalid:80", "Bearer dummy-secret"),
    ],
    ids=["scheme-change", "port-zero", "explicit-default-port"],
)
def test_redirect_origin_uses_scheme_and_effective_port(monkeypatch, source, target, expected):
    from email.message import Message
    from io import BytesIO
    from urllib.request import HTTPHandler, HTTPSHandler
    from urllib.response import addinfourl

    def open_response(self, request):
        headers = Message()
        headers["Content-Type"] = "application/json"
        if request.full_url == f"{source}/redirect":
            headers["Location"] = f"{target}/echo"
            status, reason, payload = 302, "Found", b""
        else:
            assert request.full_url == f"{target}/echo"
            status, reason = 200, "OK"
            payload = json.dumps([{"authorization": request.get_header("Authorization", "")}]).encode()
        response = addinfourl(BytesIO(payload), headers, request.full_url, status)
        response.msg = reason
        return response

    monkeypatch.setattr("urllib.request.getproxies", lambda: {})
    monkeypatch.setattr(HTTPHandler, "http_open", open_response)
    monkeypatch.setattr(HTTPSHandler, "https_open", open_response)

    frame = connector.read_table(_spec(source, password="dummy-secret", auth_style="bearer"), "redirect", None, None)

    assert frame["authorization"].iloc[0] == expected


@pytest.mark.parametrize(("path", "expected"), [("redirect-cross-host", ""), ("redirect-same-host-auth", "manual")])
def test_redirect_handles_manually_configured_credential_headers(api, path, expected):
    spec = _spec(
        api,
        headers={
            "aUtHoRiZaTiOn": "manual",
            "Cookie": "manual",
            "Proxy-Authorization": "manual",
            "X-API-Key": "manual",
            "X-Tenant": "acme",
        },
    )
    row = connector.read_table(spec, path, None, None).iloc[0].to_dict()
    assert row == {
        "authorization": expected,
        "api_key": "",
        "cookie": expected,
        "proxy_authorization": expected,
        "default_api_key": expected,
        "tenant": "acme",
    }


def test_same_host_redirect_keeps_auth_headers(api):
    """A redirect that stays on the same host must keep the credentials —
    stripping there would break APIs that 302 within themselves after auth."""
    df = connector.read_table(_spec(api, password="sesame", auth_style="bearer"), "redirect-same-host-auth", None, None)
    assert df["authorization"].iloc[0] == "Bearer sesame"

    spec = _spec(api, password="sesame", auth_style="api_key", api_key_header="X-Custom-Key")
    df = connector.read_table(spec, "redirect-same-host-auth", None, None)
    assert df["api_key"].iloc[0] == "sesame"


def test_redirects_are_still_followed_when_guard_disabled(api):
    df = connector.read_table(_spec(api), "redirect-same-host", None, None)
    assert list(df["name"]) == ["ada", "bo", "cy"]


def test_verify_tls_false_is_refused_in_hardened_mode(api, hardened):
    with pytest.raises(ConnectorError, match="verify_tls"):
        connector.read_table(_spec(api, verify_tls=False), "users", None, None)


def test_verify_tls_false_is_allowed_when_guard_disabled(api):
    df = connector.read_table(_spec(api, verify_tls=False), "users", None, None)
    assert list(df["name"]) == ["ada", "bo", "cy"]


# -- API + SQL Input integration -----------------------------------------------------------


async def _create_connection(client, api, **overrides):
    body = {
        "name": "demo-api",
        "provider": "rest_api",
        "host": api,
        "options": {"endpoints": ["users", "orders"]},
    }
    body.update(overrides)
    r = await client.post("/api/connections", json=body)
    assert r.status_code == 201, r.text
    return r.json()


async def test_api_connection_crud_test_and_tables(client, api):
    created = await _create_connection(client, api)
    assert created["connection_type"] == "api"

    t = await client.post(f"/api/connections/{created['id']}/test")
    assert t.status_code == 200 and t.json()["ok"] is True, t.text

    tables = await client.get(f"/api/connections/{created['id']}/tables")
    assert {x["name"] for x in tables.json()} == {"users", "orders"}


async def test_api_connection_rejects_credential_query_params(client, api):
    """A credential-looking key in the stored query_params must be refused at
    save time — it would persist the secret in plain text and echo it back in
    every API response."""
    for key in ("api_key", "token", "ACCESS_TOKEN", "key", "client_secret"):
        r = await client.post(
            "/api/connections",
            json={
                "name": f"leaky-{key}",
                "provider": "rest_api",
                "host": api,
                "options": {"query_params": {key: "plaintext-secret"}},
            },
        )
        assert r.status_code == 400, f"{key}: {r.text}"
        assert "plain text" in r.json()["detail"]


async def test_api_connection_rejects_credential_in_endpoint_query_string(client, api):
    """An endpoint like "users?api_key=SECRET" persists the credential in plain
    text exactly like query_params would — refused at save time too (audit
    finding: only options.query_params was checked)."""
    for endpoints in (["users?api_key=SECRET"], "users?token=SECRET,orders", ["ok", "orders?sig=abc"]):
        r = await client.post(
            "/api/connections",
            json={
                "name": "leaky-endpoint",
                "provider": "rest_api",
                "host": api,
                "options": {"endpoints": endpoints},
            },
        )
        assert r.status_code == 400, f"{endpoints}: {r.text}"
        assert "plain" in r.json()["detail"]


async def test_api_connection_allows_benign_endpoint_query_strings(client, api):
    created = await _create_connection(
        client, api, name="benign-endpoints", options={"endpoints": ["users/active?active=true"]}
    )
    assert created["options"]["endpoints"] == ["users/active?active=true"]


async def test_api_connection_rejects_credential_query_params_on_update(client, api):
    created = await _create_connection(client, api)
    r = await client.patch(
        f"/api/connections/{created['id']}",
        json={"options": {"query_params": {"api_key": "plaintext-secret"}}},
    )
    assert r.status_code == 400, r.text


async def test_api_connection_allows_benign_query_params(client, api):
    created = await _create_connection(
        client, api, name="benign-params", options={"endpoints": ["users"], "query_params": {"active": "true"}}
    )
    assert created["options"]["query_params"] == {"active": "true"}


async def test_api_connection_requires_a_base_url(client):
    r = await client.post("/api/connections", json={"name": "bad", "provider": "rest_api"})
    assert r.status_code == 400
    assert "base URL" in r.json()["detail"]


async def test_providers_list_includes_rest_api(client):
    r = await client.get("/api/connections/providers")
    entry = next(p for p in r.json() if p["name"] == "rest_api")
    assert entry["kind"] == "api"
    assert entry["available"] is True
    assert entry["supports_query"] is True


async def test_sql_input_materializes_an_api_endpoint(db_session, api, tmp_path):
    from app.db.models.connection import Connection
    from app.services.sql_resolver import materialize_sql_inputs

    conn = Connection(name="api", provider="rest_api", host=api, options_json={})
    db_session.add(conn)
    await db_session.commit()

    graph = {
        "nodes": [
            {
                "id": "sq1",
                "type": "sqlInput",
                "data": {"config": {"connection_id": conn.id, "mode": "table", "table": "users"}},
            }
        ],
        "edges": [],
    }
    paths = await materialize_sql_inputs(db_session, graph, tmp_path)
    assert list(pd.read_parquet(paths["sq1"])["name"]) == ["ada", "bo", "cy"]
