"""Connection management endpoints.

GET/POST   /api/connections
GET        /api/connections/providers
GET/PATCH/DELETE /api/connections/{id}
POST       /api/connections/{id}/test
GET        /api/connections/{id}/tables
"""

import sys

import pandas as pd
import pytest
from httpx import AsyncClient

from app.connectors import ConnectionSpec, get_connector, get_provider
from tests._keyring_fake import install_fake_keyring


def _seed_sqlite(path: str) -> None:
    """Create a SQLite file with one table so list/test have something to find."""
    conn = get_connector(get_provider("sqlite"))
    spec = ConnectionSpec(provider="sqlite", database=path)
    df = pd.DataFrame({"id": [1, 2], "name": ["a", "b"]})
    conn.write_table(spec, df, "users", None, "replace")


@pytest.mark.skipif(
    sys.platform == "win32", reason="Windows resolves '..' before links, so the driver and the check already agree"
)
def test_sqlite_uses_the_confined_canonical_file(tmp_path, monkeypatch):
    """The driver must open the same file whose resolved path was authorized."""
    from app.core.config import get_settings

    allowed = tmp_path / "allowed"
    child = allowed / "child"
    child.mkdir(parents=True)
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "alias").symlink_to(child, target_is_directory=True)
    _seed_sqlite(str(allowed / "warehouse.db"))
    connector = get_connector(get_provider("sqlite"))
    connector.write_table(
        ConnectionSpec(provider="sqlite", database=str(outside / "warehouse.db")),
        pd.DataFrame({"id": [1]}),
        "outside_only",
        None,
        "replace",
    )
    monkeypatch.setattr(get_settings(), "STORAGE_ALLOWED_ROOTS", [str(allowed)])
    spec = ConnectionSpec(provider="sqlite", database=str(outside / "alias" / ".." / "warehouse.db"))
    assert {table.name for table in connector.list_tables(spec)} == {"users"}


async def _create(client: AsyncClient, **overrides) -> dict:
    body = {"name": "wh", "provider": "sqlite", "database": "/tmp/x.db"}
    body.update(overrides)
    r = await client.post("/api/connections", json=body)
    assert r.status_code == 201, r.text
    return r.json()


async def test_create_and_list(client: AsyncClient):
    created = await _create(client, name="warehouse")
    assert created["provider"] == "sqlite"
    listed = await client.get("/api/connections")
    assert listed.status_code == 200
    assert any(c["id"] == created["id"] for c in listed.json())


async def test_response_never_exposes_a_password(client: AsyncClient):
    created = await _create(client, name="secretive", password_env="PG_PASSWORD")
    # Only the env-var NAME is returned — never a 'password' field/value.
    assert created["password_env"] == "PG_PASSWORD"
    assert "password" not in created


async def test_duplicate_name_conflicts(client: AsyncClient):
    await _create(client, name="dup")
    r = await client.post("/api/connections", json={"name": "dup", "provider": "sqlite", "database": "/tmp/y.db"})
    assert r.status_code == 409


async def test_validation_requires_fields(client: AsyncClient):
    # SQLite needs a database path.
    r = await client.post("/api/connections", json={"name": "bad", "provider": "sqlite"})
    assert r.status_code == 400
    # Postgres needs a host.
    r2 = await client.post("/api/connections", json={"name": "pg", "provider": "postgresql", "database": "d"})
    assert r2.status_code == 400


async def test_unknown_provider_rejected(client: AsyncClient):
    r = await client.post("/api/connections", json={"name": "x", "provider": "oracle9000", "database": "d"})
    assert r.status_code == 400


async def test_providers_endpoint_reports_availability(client: AsyncClient):
    r = await client.get("/api/connections/providers")
    assert r.status_code == 200
    providers = {p["name"]: p for p in r.json()}
    assert providers["sqlite"]["available"] is True
    assert "postgresql" in providers and "mongodb" in providers


async def test_test_endpoint_success_for_sqlite(client: AsyncClient, tmp_path):
    db = str(tmp_path / "warehouse.db")
    _seed_sqlite(db)
    created = await _create(client, name="real", database=db)
    r = await client.post(f"/api/connections/{created['id']}/test")
    assert r.status_code == 200
    assert r.json()["ok"] is True


async def test_test_endpoint_reports_missing_driver(client: AsyncClient):
    # MySQL driver isn't installed in CI → ok=False with an install hint, not a crash.
    created = await _create(client, name="mysqlconn", provider="mysql", host="localhost", database="d")
    r = await client.post(f"/api/connections/{created['id']}/test")
    assert r.status_code == 200
    body = r.json()
    assert body["ok"] is False
    assert "driver" in body["message"].lower()


async def test_test_records_success_status(client: AsyncClient, tmp_path):
    db = str(tmp_path / "ok.db")
    _seed_sqlite(db)
    created = await _create(client, name="ok-conn", database=db)
    # Before any test, no result is recorded.
    before = (await client.get(f"/api/connections/{created['id']}")).json()
    assert before["last_tested_at"] is None
    assert before["last_test_status"] is None
    assert before["last_test_error"] is None

    r = await client.post(f"/api/connections/{created['id']}/test")
    assert r.json()["ok"] is True

    after = (await client.get(f"/api/connections/{created['id']}")).json()
    assert after["last_tested_at"] is not None  # attempt recorded
    assert after["last_test_status"] == "ok"
    assert after["last_test_error"] is None  # cleared on success


async def test_test_records_failure_status_and_error(client: AsyncClient):
    # Missing driver → a recorded "failed" result with the message as the error.
    created = await _create(client, name="fail-conn", provider="mysql", host="localhost", database="d")
    r = await client.post(f"/api/connections/{created['id']}/test")
    assert r.json()["ok"] is False

    after = (await client.get(f"/api/connections/{created['id']}")).json()
    assert after["last_tested_at"] is not None
    assert after["last_test_status"] == "failed"
    assert "driver" in (after["last_test_error"] or "").lower()


async def test_test_failure_then_success_clears_error(client: AsyncClient, tmp_path):
    """A later passing test must not leave the previous failure's error lingering."""
    db = str(tmp_path / "recover.db")
    # A path inside a directory that doesn't exist: SQLite can't create the file.
    bad = str(tmp_path / "missing-dir" / "x.db")
    created = await _create(client, name="recover-conn", database=bad)
    await client.post(f"/api/connections/{created['id']}/test")
    failed = (await client.get(f"/api/connections/{created['id']}")).json()
    assert failed["last_test_status"] == "failed"

    # Point it at a real DB and re-test.
    _seed_sqlite(db)
    patched = await client.patch(f"/api/connections/{created['id']}", json={"database": db})
    assert patched.status_code == 200, patched.text
    await client.post(f"/api/connections/{created['id']}/test")

    ok = (await client.get(f"/api/connections/{created['id']}")).json()
    assert ok["last_test_status"] == "ok"
    assert ok["last_test_error"] is None


async def test_editing_connectivity_field_clears_stale_test_result(client: AsyncClient, tmp_path):
    """Editing host/database/etc. clears the recorded test result, so a stale 'ok'
    never vouches for a config that was never tested."""
    db = str(tmp_path / "edit.db")
    _seed_sqlite(db)
    created = await _create(client, name="edit-conn", database=db)
    await client.post(f"/api/connections/{created['id']}/test")
    assert (await client.get(f"/api/connections/{created['id']}")).json()["last_test_status"] == "ok"

    # Repointing the database is connectivity-relevant → the stale result is cleared.
    await client.patch(f"/api/connections/{created['id']}", json={"database": str(tmp_path / "other.db")})
    after = (await client.get(f"/api/connections/{created['id']}")).json()
    assert after["last_test_status"] is None
    assert after["last_tested_at"] is None
    assert after["last_test_error"] is None


async def test_renaming_connection_keeps_test_result(client: AsyncClient, tmp_path):
    """A non-connectivity edit (rename) does not clear the recorded test result."""
    db = str(tmp_path / "keep.db")
    _seed_sqlite(db)
    created = await _create(client, name="keep-conn", database=db)
    await client.post(f"/api/connections/{created['id']}/test")

    await client.patch(f"/api/connections/{created['id']}", json={"name": "renamed-conn"})
    after = (await client.get(f"/api/connections/{created['id']}")).json()
    assert after["last_test_status"] == "ok"  # unchanged by a pure rename


async def test_list_tables_for_sqlite(client: AsyncClient, tmp_path):
    db = str(tmp_path / "tables.db")
    _seed_sqlite(db)
    created = await _create(client, name="tbls", database=db)
    r = await client.get(f"/api/connections/{created['id']}/tables")
    assert r.status_code == 200
    assert any(t["name"] == "users" for t in r.json())


async def test_test_config_before_saving(client: AsyncClient, tmp_path):
    # A valid SQLite payload tests OK without being saved first.
    db = str(tmp_path / "probe.db")
    _seed_sqlite(db)
    r = await client.post(
        "/api/connections/test-config",
        json={"name": "x", "provider": "sqlite", "database": db},
    )
    assert r.status_code == 200
    assert r.json()["ok"] is True
    # Nothing was persisted by a test.
    listed = await client.get("/api/connections")
    assert listed.json() == []


async def test_test_config_reports_problems(client: AsyncClient):
    # Missing required field → ok=False (not a 500).
    bad = await client.post("/api/connections/test-config", json={"name": "x", "provider": "sqlite"})
    assert bad.status_code == 200
    assert bad.json()["ok"] is False
    # Missing driver → ok=False with an install hint.
    mysql = await client.post(
        "/api/connections/test-config",
        json={"name": "x", "provider": "mysql", "host": "localhost", "database": "d"},
    )
    assert mysql.json()["ok"] is False
    assert "driver" in mysql.json()["message"].lower()


async def test_update_and_delete(client: AsyncClient):
    created = await _create(client, name="temp")
    patched = await client.patch(f"/api/connections/{created['id']}", json={"name": "renamed"})
    assert patched.status_code == 200
    assert patched.json()["name"] == "renamed"

    deleted = await client.delete(f"/api/connections/{created['id']}")
    assert deleted.status_code == 204
    missing = await client.get(f"/api/connections/{created['id']}")
    assert missing.status_code == 404


# -- password_env validation -----------------------------------------------


async def test_valid_password_env_names_are_accepted(client: AsyncClient):
    """Valid POSIX env var names (letters, digits, underscores) are accepted."""
    for name in ["DB_PASS", "db_password", "MY_SECRET_123", "_LEADING_UNDERSCORE"]:
        r = await client.post(
            "/api/connections",
            json={"name": f"conn_{name}", "provider": "sqlite", "database": "/tmp/x.db", "password_env": name},
        )
        assert r.status_code == 201, f"Expected 201 for password_env={name!r}, got {r.status_code}: {r.text}"


async def test_invalid_password_env_names_are_rejected(client: AsyncClient):
    """Env var names that start with a digit or contain special chars are rejected at the schema level."""
    for bad in ["1STARTS_WITH_DIGIT", "has space", "has-dash", "has$dollar", ""]:
        if not bad:
            continue  # None/empty means "no password" and is valid
        r = await client.post(
            "/api/connections",
            json={"name": "bad_conn", "provider": "sqlite", "database": "/tmp/x.db", "password_env": bad},
        )
        assert r.status_code == 422, f"Expected 422 for password_env={bad!r}, got {r.status_code}"


# -- OS keychain secret endpoints --------------------------------------------


async def test_keyring_store_status_and_delete(client: AsyncClient, monkeypatch):
    store = install_fake_keyring(monkeypatch)

    # Availability probe reports a usable keychain.
    avail = await client.get("/api/connections/keyring")
    assert avail.status_code == 200
    assert avail.json()["available"] is True

    # Not present yet.
    before = await client.get("/api/connections/keyring/pg-main")
    assert before.status_code == 200
    assert before.json() == {"name": "pg-main", "exists": False, "reference": "keyring:pg-main"}

    # Store it — response carries the reference, never the value.
    created = await client.post("/api/connections/keyring", json={"name": "pg-main", "value": "hunter2"})
    assert created.status_code == 201, created.text
    body = created.json()
    assert body == {"name": "pg-main", "exists": True, "reference": "keyring:pg-main"}
    assert "hunter2" not in created.text
    # The value really landed in the (fake) keychain, namespaced to ciaren.
    assert store["ciaren\x00pg-main"] == "hunter2"

    # Now present.
    after = await client.get("/api/connections/keyring/pg-main")
    assert after.json()["exists"] is True

    # A connection can reference it and resolve at connect time.
    conn = await _create(client, name="via-keyring", password_env="keyring:pg-main")
    assert conn["password_env"] == "keyring:pg-main"

    # Delete it.
    gone = await client.delete("/api/connections/keyring/pg-main")
    assert gone.status_code == 204
    assert "ciaren\x00pg-main" not in store


async def test_keyring_store_refuses_clobber_without_overwrite(client: AsyncClient, monkeypatch):
    install_fake_keyring(monkeypatch)
    first = await client.post("/api/connections/keyring", json={"name": "shared", "value": "a"})
    assert first.status_code == 201
    # A second connection's secret under the same name is refused (would clobber).
    clash = await client.post("/api/connections/keyring", json={"name": "shared", "value": "b"})
    assert clash.status_code == 409
    # Explicit overwrite replaces it.
    ok = await client.post("/api/connections/keyring", json={"name": "shared", "value": "b", "overwrite": True})
    assert ok.status_code == 201


async def test_keyring_store_rejects_bad_name_and_oversize(client: AsyncClient, monkeypatch):
    install_fake_keyring(monkeypatch)
    bad = await client.post("/api/connections/keyring", json={"name": "bad name", "value": "x"})
    assert bad.status_code == 422
    empty = await client.post("/api/connections/keyring", json={"name": "ok", "value": ""})
    assert empty.status_code == 422
    big = await client.post("/api/connections/keyring", json={"name": "ok", "value": "x" * 4097})
    assert big.status_code == 422


async def test_keyring_validation_errors_never_echo_the_secret(client: AsyncClient, monkeypatch):
    """A 422 must not leak the submitted secret value in its body (the default
    FastAPI handler echoes `input`; a global handler redacts it)."""
    install_fake_keyring(monkeypatch)
    secret = "TOPSECRET-do-not-leak-1234567890"
    # Oversize value → 422 on the value field.
    oversize = await client.post("/api/connections/keyring", json={"name": "ok", "value": secret + "x" * 4097})
    assert oversize.status_code == 422
    assert secret not in oversize.text
    # Missing name, but value present → 422 whose input would be the whole body.
    missing_name = await client.post("/api/connections/keyring", json={"value": secret})
    assert missing_name.status_code == 422
    assert secret not in missing_name.text


async def test_keyring_unavailable_on_headless(client: AsyncClient, monkeypatch):
    install_fake_keyring(monkeypatch, available=False)
    avail = await client.get("/api/connections/keyring")
    assert avail.status_code == 200
    assert avail.json()["available"] is False


async def test_keyring_delete_missing_is_400(client: AsyncClient, monkeypatch):
    install_fake_keyring(monkeypatch)
    r = await client.delete("/api/connections/keyring/absent")
    assert r.status_code == 400


async def test_password_env_cannot_name_app_config(client: AsyncClient):
    """Ciaren's own config vars (API token, webhook secrets, …) are never usable
    as a connection secret — that would let a connection exfiltrate them to a
    user-chosen host."""
    r = await client.post(
        "/api/connections",
        json={
            "name": "sneaky",
            "provider": "sqlite",
            "database": "/tmp/x.db",
            "password_env": "CIAREN_API_TOKEN",
        },
    )
    assert r.status_code == 400
    assert "configuration" in r.json()["detail"].lower()


async def test_secret_env_allowlist_enforced(client: AsyncClient, monkeypatch):
    """With CIAREN_SECRET_ENV_ALLOWLIST set, only listed names (or `PREFIX*`
    entries) are accepted; anything else is refused at save time."""
    from app.core.config import get_settings

    monkeypatch.setattr(get_settings(), "SECRET_ENV_ALLOWLIST", ["PG_*", "MY_DB_PASSWORD"])
    denied = await client.post(
        "/api/connections",
        json={"name": "denied", "provider": "sqlite", "database": "/tmp/x.db", "password_env": "AWS_SECRET_KEY"},
    )
    assert denied.status_code == 400
    assert "allowlist" in denied.json()["detail"].lower()
    for ok_name in ("PG_PASSWORD", "MY_DB_PASSWORD"):
        r = await client.post(
            "/api/connections",
            json={"name": f"ok-{ok_name}", "provider": "sqlite", "database": "/tmp/x.db", "password_env": ok_name},
        )
        assert r.status_code == 201, r.text


async def test_keyring_and_file_secret_refs_accepted(client: AsyncClient, monkeypatch, tmp_path):
    """The new reference schemes save fine; file: refs are confined at save time."""
    from app.core.config import get_settings

    r = await client.post(
        "/api/connections",
        json={"name": "kr", "provider": "sqlite", "database": "/tmp/x.db", "password_env": "keyring:pg-main"},
    )
    assert r.status_code == 201, r.text

    monkeypatch.setattr(get_settings(), "SECRET_FILE_DIRS", [str(tmp_path / "secrets")])
    ok = await client.post(
        "/api/connections",
        json={
            "name": "file-ok",
            "provider": "sqlite",
            "database": "/tmp/x.db",
            "password_env": f"file:{tmp_path / 'secrets' / 'pg'}",
        },
    )
    assert ok.status_code == 201, ok.text
    outside = await client.post(
        "/api/connections",
        json={
            "name": "file-outside",
            "provider": "sqlite",
            "database": "/tmp/x.db",
            "password_env": f"file:{tmp_path / 'elsewhere' / 'pg'}",
        },
    )
    assert outside.status_code == 400
    assert "secrets folder" in outside.json()["detail"].lower()


async def test_unknown_secret_scheme_rejected(client: AsyncClient):
    r = await client.post(
        "/api/connections",
        json={"name": "bad-scheme", "provider": "sqlite", "database": "/tmp/x.db", "password_env": "vault:pg"},
    )
    assert r.status_code == 422


@pytest.fixture
def odbc_drivers(monkeypatch):
    """Stand in for pyodbc, which lists the ODBC drivers installed on the host."""
    import types

    installed = ["ODBC Driver 18 for SQL Server", "SQL Server Native Client 11.0"]
    monkeypatch.setitem(sys.modules, "pyodbc", types.SimpleNamespace(drivers=lambda: installed))


@pytest.mark.parametrize(
    ("option", "expected"),
    [
        ("flag;Server", "not allowed"),
        ("flag=value", "not allowed"),
        ("Server ", "not allowed"),
        ("flag\x00", "not allowed"),
        ("TrustServerCertificate", "Accepted driver attributes"),
    ],
)
def test_sql_option_names_cannot_inject_driver_attributes(monkeypatch, odbc_drivers, option, expected):
    from sqlalchemy.dialects.mssql.pyodbc import MSDialect_pyodbc

    from app.connectors.base import ConnectorError
    from app.connectors.sql import SqlConnector

    def driver_handoff(url, **kwargs):
        args, _ = MSDialect_pyodbc().create_connect_args(url)
        assert "DRIVER={ODBC Driver 18 for SQL Server}" in args[0]
        assert "TrustServerCertificate=dummy" in args[0]
        raise ConnectorError("Accepted driver attributes")

    monkeypatch.setattr("app.connectors.sql.create_engine", driver_handoff)
    spec = ConnectionSpec(
        provider="mssql",
        host="db.example.invalid",
        database="dummy",
        options={"driver": "ODBC Driver 18 for SQL Server", option: "dummy"},
    )
    with pytest.raises(ConnectorError, match=expected):
        SqlConnector().test_connection(spec)


def test_sql_options_cannot_override_target(odbc_drivers):
    """Driver options that redirect the connection (host/odbc_connect/…) are
    refused — they would bypass the SSRF guard, which only checks spec.host."""
    from app.connectors.base import ConnectorError
    from app.connectors.sql import SqlConnector

    for options in (
        {"host": "internal-db"},
        {"ODBC_CONNECT": "DRIVER=x;SERVER=evil"},
        {"port": "9999"},
        {"service": "other-target"},  # psycopg: loads the target from pg_service.conf
        {"read_default_file": "/tmp/evil.cnf"},  # pymysql: option file with host/creds
        {"local_infile": "1"},  # pymysql: lets the server read files on this host
        {"Failover_Partner": "evil"},  # ODBC: a second target
        {"failover partner": "evil"},
        {"FILEDSN": "\\\\attacker\\share\\x.dsn"},  # ODBC: target from a DSN file
        {"SaveFile": "C:\\Users\\x.dsn"},  # ODBC: writes a file on this host
        {"servername": "other"},  # FreeTDS: target from freetds.conf
        {"proxy_host": "internal"},  # snowflake: a proxy for the whole process
        {"sslkeylogfile": "/tmp/keys"},  # libpq: writes TLS secrets to any path
    ):
        spec = ConnectionSpec(provider="postgresql", host="db.example.com", database="d", options=options)
        with pytest.raises(ConnectorError, match="not allowed"):
            SqlConnector()._url(spec)
    for driver in ("/tmp/evil.so", "C:\\evil\\driver.dll", "libevil"):
        spec = ConnectionSpec(provider="mssql", host="db.example.com", database="d", options={"driver": driver})
        with pytest.raises(ConnectorError, match="installed ODBC driver"):
            SqlConnector()._url(spec)
    for driver in ("SQL Server Native Client 11.0", "odbc driver 18 for sql server"):
        spec = ConnectionSpec(provider="mssql", host="db.example.com", database="d", options={"driver": driver})
        assert SqlConnector()._url(spec).query["driver"] == driver
    # Benign driver options still pass through.
    spec = ConnectionSpec(provider="postgresql", host="db.example.com", database="d", options={"sslmode": "require"})
    assert SqlConnector()._url(spec).query["sslmode"] == "require"


async def test_api_connection_rejects_secret_headers(client: AsyncClient):
    """A static Authorization/API-key header would store the credential in plain
    text — refused in favor of auth_style + the secret env var."""
    r = await client.post(
        "/api/connections",
        json={
            "name": "leaky-api",
            "provider": "rest_api",
            "host": "https://api.example.com",
            "options": {"headers": {"Authorization": "Bearer hardcoded-token"}},
        },
    )
    assert r.status_code == 400
    assert "authentication settings" in r.json()["detail"].lower()
    # Non-secret custom headers are fine.
    ok = await client.post(
        "/api/connections",
        json={
            "name": "ok-api",
            "provider": "rest_api",
            "host": "https://api.example.com",
            "options": {"headers": {"Accept-Language": "en"}},
        },
    )
    assert ok.status_code == 201, ok.text


# -- Delete-in-use guard ------------------------------------------------------


async def test_delete_connection_used_by_flow_conflicts(client: AsyncClient):
    created = await _create(client, name="in-use")
    graph = {
        "nodes": [
            {
                "id": "in1",
                "type": "sqlInput",
                "data": {"config": {"connection_id": created["id"], "mode": "table", "table": "t"}},
            },
            # A node with null data must not crash the reference scan.
            {"id": "odd", "type": "filterRows", "data": None},
        ],
        "edges": [],
    }
    flow = await client.post("/api/flows", json={"name": "uses-conn", "graph_json": graph})
    assert flow.status_code == 201, flow.text

    refused = await client.delete(f"/api/connections/{created['id']}")
    assert refused.status_code == 409
    assert "uses-conn" in refused.json()["detail"]
    # The connection is still there.
    assert (await client.get(f"/api/connections/{created['id']}")).status_code == 200

    forced = await client.delete(f"/api/connections/{created['id']}?force=true")
    assert forced.status_code == 204
    assert (await client.get(f"/api/connections/{created['id']}")).status_code == 404


async def test_delete_unused_connection_needs_no_force(client: AsyncClient):
    created = await _create(client, name="unused")
    r = await client.delete(f"/api/connections/{created['id']}")
    assert r.status_code == 204


# -- MLflow tracking connection ---------------------------------------------


async def test_mlflow_provider_listed(client: AsyncClient):
    r = await client.get("/api/connections/providers")
    providers = {p["name"]: p for p in r.json()}
    assert "mlflow" in providers
    assert providers["mlflow"]["kind"] == "mlflow"


async def test_mlflow_connection_requires_uri(client: AsyncClient):
    r = await client.post("/api/connections", json={"name": "ml-bad", "provider": "mlflow"})
    assert r.status_code == 400
    assert "tracking uri" in r.json()["detail"].lower()


@pytest.fixture
def mlflow_sdk(monkeypatch):
    import sys
    from importlib.machinery import ModuleSpec
    from types import SimpleNamespace

    sdk = SimpleNamespace(
        __spec__=ModuleSpec("mlflow", loader=None),
        tracking_uri=None,
        registry_uri=None,
        searched=False,
    )
    sdk.set_tracking_uri = lambda uri: setattr(sdk, "tracking_uri", uri)
    sdk.get_tracking_uri = lambda: sdk.tracking_uri
    sdk.set_registry_uri = lambda uri: setattr(sdk, "registry_uri", uri)
    sdk.get_registry_uri = lambda: sdk.registry_uri or sdk.tracking_uri
    sdk.search_experiments = lambda **kwargs: setattr(sdk, "searched", True) or []
    sdk.tracking = SimpleNamespace(MlflowClient=lambda **kwargs: SimpleNamespace(search_registered_models=lambda: []))
    monkeypatch.setitem(sys.modules, "mlflow", sdk)
    monkeypatch.setattr("app.services.ml_service.ml_extension_ready", lambda: True)
    return sdk


@pytest.fixture
def hardened_mlflow(monkeypatch):
    from app.core.config import get_settings

    monkeypatch.setenv("CIAREN_CONNECTOR_BLOCK_PRIVATE_HOSTS", "true")
    monkeypatch.setenv("MLFLOW_ALLOW_HTTP_REDIRECTS", "true")
    get_settings.cache_clear()


@pytest.mark.parametrize("saved", [False, True])
@pytest.mark.parametrize(
    "uri",
    [
        "http://127.0.0.1:5000",
        "https://server%2Eexample.invalid/",
        "postgresql://localhost/mlflow",
        "file://server.invalid/share/mlruns",
        "file:///%2Fserver.invalid/share/mlruns",
        r"\\server.invalid\share\mlruns",
        "sqlite://///server.invalid/share/mlflow.db",
        "sqlite:///file:mlflow.db?uri=true",
    ],
)
async def test_mlflow_connection_test_obeys_private_host_policy(client, mlflow_sdk, hardened_mlflow, saved, uri):
    payload = {"name": "blocked-mlflow", "provider": "mlflow", "database": uri}
    if saved:
        created = await _create(client, **payload)
        response = await client.post(f"/api/connections/{created['id']}/test")
    else:
        response = await client.post("/api/connections/test-config", json=payload)
    assert response.status_code == 200, response.text
    assert response.json()["ok"] is False
    assert "blocked" in response.json()["message"].lower()
    assert mlflow_sdk.tracking_uri is None
    assert not mlflow_sdk.searched


@pytest.mark.parametrize(
    ("target", "uri"),
    [
        ("tracking", "postgresql://subject:synthetic-secret@localhost/mlflow"),
        ("ciaren_registry", "postgresql://subject:synthetic-secret@localhost/mlflow"),
        ("sdk_registry", "postgresql://subject:synthetic-secret@localhost/mlflow"),
        ("tracking", "https://subject:synthetic-secret@8.8.8.8:65536"),
    ],
    ids=["network-tracking", "network-ciaren-registry", "network-sdk-registry", "invalid-port"],
)
async def test_mlflow_models_reject_denied_destination_without_echoing_uri(
    client, monkeypatch, mlflow_sdk, hardened_mlflow, target, uri
):
    from app.core.config import get_settings

    monkeypatch.setenv("CIAREN_ML_ENABLED", "true")
    if target == "tracking":
        await _create(client, name="blocked-mlflow", provider="mlflow", database=uri)
    elif target == "ciaren_registry":
        monkeypatch.setenv("CIAREN_MLFLOW_REGISTRY_URI", uri)
    else:
        mlflow_sdk.registry_uri = uri
    get_settings.cache_clear()

    response = await client.get("/api/ml/models")

    assert response.status_code == 400, response.text
    assert "blocked" in response.json()["detail"].lower()
    assert "synthetic-secret" not in response.text
    if target == "tracking":
        assert mlflow_sdk.tracking_uri is None


async def test_mlflow_models_wait_for_fluent_tracking_operation(client, mlflow_sdk, monkeypatch):
    import asyncio

    from app.ml import tracking

    lock = tracking.mlflow_tracking_lock()
    entered = asyncio.Event()
    loop = asyncio.get_running_loop()

    class ObservedLock:
        def __enter__(self):
            loop.call_soon_threadsafe(entered.set)
            return lock.__enter__()

        def __exit__(self, *args):
            return lock.__exit__(*args)

    monkeypatch.setattr(tracking, "mlflow_tracking_lock", ObservedLock)
    mlflow_sdk.tracking_uri = "file:///training"
    constructor_uris = []

    def client_factory(**kwargs):
        constructor_uris.append(kwargs)
        return mlflow_sdk.tracking_client

    mlflow_sdk.tracking_client = mlflow_sdk.tracking.MlflowClient()
    mlflow_sdk.tracking.MlflowClient = client_factory
    uri = "file:///editor"
    await _create(client, name="editor-mlflow", provider="mlflow", database=uri)

    with lock:
        response_task = asyncio.create_task(client.get("/api/ml/models"))
        lock_attempt = asyncio.create_task(entered.wait())
        try:
            await asyncio.wait({response_task, lock_attempt}, timeout=5, return_when=asyncio.FIRST_COMPLETED)
            tracking_during_lock = mlflow_sdk.tracking_uri
            attempted_while_locked = entered.is_set()
        finally:
            lock_attempt.cancel()

    response = await asyncio.wait_for(response_task, timeout=5)
    assert tracking_during_lock == "file:///training"
    assert attempted_while_locked
    assert response.status_code == 200, response.text
    assert constructor_uris == [{"tracking_uri": uri, "registry_uri": uri}]


@pytest.mark.parametrize("hardened", [False, True])
async def test_mlflow_connection_redirect_policy(client, monkeypatch, mlflow_sdk, hardened):
    import os

    from app.core.config import get_settings

    effective_settings = []

    def search_experiments(**kwargs):
        effective_settings.append(os.environ.get("MLFLOW_ALLOW_HTTP_REDIRECTS", "true"))
        return []

    monkeypatch.setenv("MLFLOW_ALLOW_HTTP_REDIRECTS", "true")
    monkeypatch.setenv("CIAREN_CONNECTOR_BLOCK_PRIVATE_HOSTS", str(hardened).lower())
    mlflow_sdk.search_experiments = search_experiments
    get_settings.cache_clear()

    response = await client.post(
        "/api/connections/test-config",
        json={"name": "public-mlflow", "provider": "mlflow", "database": "https://8.8.8.8"},
    )

    assert response.status_code == 200, response.text
    assert response.json()["ok"] is True, response.text
    assert effective_settings == ["false" if hardened else "true"]


async def test_mlflow_connection_type_is_mlflow(client: AsyncClient, tmp_path):
    created = await _create(client, name="ml-conn", provider="mlflow", database=str(tmp_path / "mlruns"))
    assert created["connection_type"] == "mlflow"


@pytest.mark.parametrize("store", ["folder", "file-uri", "sqlite"])
async def test_mlflow_connection_test_allows_local_store(client, tmp_path, mlflow_sdk, hardened_mlflow, store):
    path = tmp_path / "mlruns"
    uri = {
        "folder": str(path),
        "file-uri": path.as_uri(),
        "sqlite": f"sqlite:///{(tmp_path / 'mlflow.db').as_posix()}",
    }[store]
    created = await _create(client, name="ml-local", provider="mlflow", database=uri)
    r = await client.post(f"/api/connections/{created['id']}/test")
    assert r.status_code == 200, r.text
    assert r.json()["ok"] is True, r.text
    assert mlflow_sdk.tracking_uri == (path.as_uri() if store == "folder" else uri)
    assert mlflow_sdk.searched


async def test_mlflow_connection_test_succeeds_for_local_store(client: AsyncClient, tmp_path):
    created = await _create(client, name="ml-local", provider="mlflow", database=str(tmp_path / "mlruns"))
    r = await client.post(f"/api/connections/{created['id']}/test")
    assert r.status_code == 200
    assert r.json()["ok"] is True


async def test_test_records_last_tested_at(client: AsyncClient, tmp_path):
    db = str(tmp_path / "warehouse.db")
    _seed_sqlite(db)
    created = await _create(client, name="dated", database=db)
    assert created["last_tested_at"] is None
    await client.post(f"/api/connections/{created['id']}/test")
    after = (await client.get(f"/api/connections/{created['id']}")).json()
    assert after["last_tested_at"] is not None


async def test_mlflow_connection_is_source_of_truth(client: AsyncClient, db_session, tmp_path):
    """resolve_tracking_uri returns the connection's URI over the setting default."""
    from app.ml.tracking import resolve_tracking_uri

    uri = str(tmp_path / "custom_mlruns")
    await _create(client, name="ml-truth", provider="mlflow", database=uri)
    # db_session shares the test engine with the API client, so the row is visible.
    resolved = await resolve_tracking_uri(db_session)
    assert resolved.endswith("custom_mlruns")
