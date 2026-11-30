"""
Python code export endpoint tests.

  POST /api/flows/{flow_id}/export/python
"""

import io
import json
from typing import Any

import pandas as pd
from httpx import AsyncClient

ROWS: list[dict[str, Any]] = [
    {"name": "Alice", "age": 30},
    {"name": "Bob", "age": None},
]


async def _upload(client: AsyncClient) -> dict:
    buf = io.BytesIO()
    pd.DataFrame(ROWS).to_csv(buf, index=False)
    r = await client.post(
        "/api/datasets/upload",
        files={"file": ("people.csv", buf.getvalue(), "text/csv")},
    )
    assert r.status_code == 201, r.text
    return r.json()


async def _create_flow(client: AsyncClient, graph: dict) -> dict:
    r = await client.post("/api/flows", json={"name": "f", "graph_json": graph})
    assert r.status_code == 201, r.text
    return r.json()


def _full_graph(dataset_id: str) -> dict:
    return {
        "nodes": [
            {"id": "in1", "type": "fileInput", "data": {"config": {"dataset_id": dataset_id}}},
            {"id": "drop", "type": "dropNulls", "data": {"config": {}}},
            {"id": "out1", "type": "fileOutput", "data": {"config": {"path": "clean.csv"}}},
        ],
        "edges": [
            {"id": "e1", "source": "in1", "target": "drop"},
            {"id": "e2", "source": "drop", "target": "out1"},
        ],
    }


async def test_export_includes_portable_flow_document(client: AsyncClient) -> None:
    ds = await _upload(client)
    flow = await _create_flow(client, _full_graph(ds["id"]))
    r = await client.post(f"/api/flows/{flow['id']}/export/python")
    assert r.status_code == 200, r.text
    doc = r.json()["flow_document"]
    assert doc["format"] == "ciaren.flow/v1"
    assert doc["name"] == "f"
    assert [n["id"] for n in doc["graph_json"]["nodes"]] == ["in1", "drop", "out1"]


async def test_import_flow_strips_env_bindings(client: AsyncClient) -> None:
    ds = await _upload(client)
    flow = await _create_flow(client, _full_graph(ds["id"]))
    doc = (await client.post(f"/api/flows/{flow['id']}/export/python")).json()["flow_document"]

    # Importing recreates the structure but drops the dataset binding.
    r = await client.post("/api/flows/import", json=doc)
    assert r.status_code == 201, r.text
    imported = r.json()
    assert imported["id"] != flow["id"]
    assert imported["project_id"]  # always assigned a project
    nodes = {n["id"]: n for n in imported["graph_json"]["nodes"]}
    assert "dataset_id" not in nodes["in1"]["data"]["config"]
    assert [n["id"] for n in imported["graph_json"]["nodes"]] == ["in1", "drop", "out1"]


async def test_import_flow_honors_target_project(client: AsyncClient) -> None:
    proj = (await client.post("/api/projects", json={"name": "Imports"})).json()
    ds = await _upload(client)
    flow = await _create_flow(client, _full_graph(ds["id"]))
    doc = (await client.post(f"/api/flows/{flow['id']}/export/python")).json()["flow_document"]
    doc["project_id"] = proj["id"]

    r = await client.post("/api/flows/import", json=doc)
    assert r.status_code == 201, r.text
    assert r.json()["project_id"] == proj["id"]


async def test_import_flow_rejects_unknown_node_type(client: AsyncClient) -> None:
    doc = {
        "format": "ciaren.flow/v1",
        "name": "bad",
        "graph_json": {"nodes": [{"id": "x", "type": "totallyNotANode", "data": {}}], "edges": []},
    }
    r = await client.post("/api/flows/import", json=doc)
    assert r.status_code == 400, r.text
    assert "Unknown node types" in r.json()["detail"]


async def test_export_python_happy_path(client: AsyncClient) -> None:
    ds = await _upload(client)
    flow = await _create_flow(client, _full_graph(ds["id"]))
    r = await client.post(f"/api/flows/{flow['id']}/export/python")
    assert r.status_code == 200, r.text
    body = r.json()
    code = body["code"]
    assert "import pandas as pd" in code
    assert "pd.read_csv('people.csv')" in code  # dataset name, not server path
    assert ".dropna()" in code
    assert ".to_csv(" in code
    compile(code, "<exported>", "exec")  # must be valid Python

    # The polars equivalent is generated alongside it.
    polars = body["polars"]
    assert "import polars as pl" in polars
    assert "pl.read_csv('people.csv')" in polars
    assert ".drop_nulls()" in polars
    assert ".write_csv(" in polars
    compile(polars, "<exported-polars>", "exec")

    # ...and the optimized lazy polars variant.
    polars_lazy = body["polars_lazy"]
    assert "pl.scan_csv('people.csv')" in polars_lazy
    assert ".collect().write_csv(" in polars_lazy
    compile(polars_lazy, "<exported-polars-lazy>", "exec")


async def test_export_notebooks_are_opt_in(client: AsyncClient) -> None:
    ds = await _upload(client)
    flow = await _create_flow(client, _full_graph(ds["id"]))
    notebook_fields = {"notebook": "code", "notebook_polars": "polars", "notebook_polars_lazy": "polars_lazy"}

    default = (await client.post(f"/api/flows/{flow['id']}/export/python")).json()
    assert {field: default[field] for field in notebook_fields} == dict.fromkeys(notebook_fields)

    r = await client.post(f"/api/flows/{flow['id']}/export/python?include_notebooks=true")
    assert r.status_code == 200, r.text
    body = r.json()
    for field, script_field in notebook_fields.items():
        nb = json.loads(body[field])
        assert nb["nbformat"] == 4
        assert nb["cells"][0] == {"cell_type": "markdown", "id": "cell-0", "metadata": {}, "source": ["# f"]}
        # Each notebook carries the script of its own engine variant.
        cells = "\n".join("".join(c["source"]) for c in nb["cells"][1:])
        script = body[script_field]
        assert [ln for ln in cells.splitlines() if ln.strip()] == [ln for ln in script.splitlines() if ln.strip()]


async def test_export_free_intermediates_adds_del(client: AsyncClient) -> None:
    ds = await _upload(client)
    graph = _full_graph(ds["id"])
    # Fan the input out to a second sink so an intermediate actually outlives its
    # producer — on a purely linear chain variable reuse leaves nothing to free.
    graph["nodes"].append({"id": "out2", "type": "fileOutput", "data": {"config": {"path": "raw.csv"}}})
    graph["edges"].append({"id": "e3", "source": "in1", "target": "out2"})
    flow = await _create_flow(client, graph)
    r = await client.post(f"/api/flows/{flow['id']}/export/python?free_intermediates=true")
    assert r.status_code == 200, r.text
    body = r.json()
    # del appears in the materializing scripts but never in the lazy one.
    assert "del df_people" in body["code"]
    assert "del df_people" in body["polars"]
    assert "del " not in body["polars_lazy"]
    compile(body["code"], "<exported-del>", "exec")


async def test_export_linear_chain_reuses_variable(client: AsyncClient) -> None:
    ds = await _upload(client)
    flow = await _create_flow(client, _full_graph(ds["id"]))
    body = (await client.post(f"/api/flows/{flow['id']}/export/python")).json()
    # in -> dropNulls -> out is a straight line: one variable named after the
    # uploaded dataset (people.csv), reassigned in place.
    assert "df_people = df_people.dropna()" in body["code"]
    assert "df_people = df_people.drop_nulls()" in body["polars"]
    assert "df_1" not in body["code"] and "df_1" not in body["polars"]


async def test_export_python_missing_flow(client: AsyncClient) -> None:
    r = await client.post("/api/flows/nope/export/python")
    assert r.status_code == 404


def test_sql_codegen_duckdb_driver_name() -> None:
    """DuckDB nodes must emit 'duckdb:///' not fall back to the bare provider name."""
    from app.engine.sql_codegen import engine_url_expr

    expr = engine_url_expr({"provider": "duckdb", "database": "/data/warehouse.ddb"})
    assert "URL.create('duckdb'" in expr
    assert "/data/warehouse.ddb" in expr
    compile(expr, "<test>", "eval")  # must be valid Python


def test_sql_codegen_snowflake_driver_name() -> None:
    """Snowflake nodes must emit the snowflake:// driver name."""
    from app.engine.sql_codegen import engine_url_expr

    expr = engine_url_expr({"provider": "snowflake", "host": "my-account", "database": "mydb", "username": "user"})
    assert "URL.create('snowflake'" in expr
    compile(expr, "<test>", "eval")


def test_sql_codegen_rejects_invalid_password_env() -> None:
    """An invalid password_env name must raise ValueError, not silently emit broken code."""
    import pytest

    from app.engine.sql_codegen import engine_url_expr

    for bad in ["1STARTS_DIGIT", "has space", "has-dash", "has$dollar"]:
        with pytest.raises(ValueError, match="password_env"):
            engine_url_expr({"provider": "postgresql", "host": "localhost", "database": "db", "password_env": bad})


def test_sql_codegen_secret_reference_schemes() -> None:
    """keyring:/file: references emit the matching fetch code (never a value)."""
    from app.engine.sql_codegen import engine_url_parts, sql_secret_imports

    base = {"provider": "postgresql", "host": "localhost", "database": "db", "username": "u"}
    _, env = engine_url_parts({**base, "password_env": "PG_PASSWORD"})
    assert "os.environ['PG_PASSWORD']" in env
    _, kr = engine_url_parts({**base, "password_env": "keyring:pg-main"})
    assert "keyring.get_password('ciaren', 'pg-main')" in kr
    # file: refs fetch via a named prelude statement, not inline (the path may
    # carry backslashes/quotes, illegal in f-string expressions before 3.12).
    prelude, fl = engine_url_parts({**base, "password_env": "file:/run/secrets/pg"}, secret_var="_secret_1")
    assert prelude == ["_secret_1 = Path('/run/secrets/pg').read_text(encoding='utf-8').strip()"]
    assert "password=_secret_1" in fl
    for expr in (env, kr, fl):
        compile(expr, "<test>", "eval")

    imports = sql_secret_imports(
        {
            "c1": {**base, "password_env": "keyring:pg-main"},
            "c2": {**base, "password_env": "file:/run/secrets/pg"},
            "c3": {**base, "password_env": "PG_PASSWORD"},
        }
    )
    assert "import keyring" in imports
    assert "from pathlib import Path" in imports
    assert sql_secret_imports({"c": {**base, "password_env": "PG_PASSWORD"}}) == []


def test_sql_codegen_hostile_file_paths_stay_inert_and_compile() -> None:
    """Adversarial file: paths (Windows backslashes, quotes, braces, code-shaped
    text) must produce a script that compiles with the payload trapped in a
    string literal — on any Python version's f-string rules (prelude, not inline)."""
    from app.engine.sql_codegen import engine_url_parts

    base = {"provider": "postgresql", "host": "localhost", "database": "db", "username": "u"}
    hostile = [
        r"file:C:\secrets\pw",
        "file:/run/secrets/o'brien",
        "file:/run/secrets/{brace}",
        "file:/run/secrets/x')+__import__('os').system('id')#",
    ]
    for ref in hostile:
        prelude, expr = engine_url_parts({**base, "password_env": ref}, secret_var="_secret_1")
        script = "\n".join(["from pathlib import Path", *prelude, f"x = {expr}"])
        compile(script, "<test>", "exec")  # valid …
        assert "__import__" not in expr  # … and the payload never leaves the prelude literal
        assert prelude[0].startswith("_secret_1 = Path(")


def test_sql_codegen_hostile_host_user_database_stay_inert() -> None:
    """host/username/database are connection-author-controlled. A value carrying a
    quote/brace/newline/code-shaped payload must stay trapped in a repr'd string
    argument to URL.create — never break out of the generated script (which on a
    shared deployment would inject code into whoever exports and runs the flow)."""
    from app.engine.sql_codegen import engine_url_parts

    payload = 'x"); __import__("os").system("id"); create_engine(URL.create("sqlite'
    cases = [
        ("postgresql", "host"),
        ("postgresql", "username"),
        ("postgresql", "database"),
        # sqlite/duckdb take a separate branch — the database path must be inert too.
        ("sqlite", "database"),
        ("duckdb", "database"),
    ]
    for provider, field in cases:
        info = {
            "provider": provider,
            "host": "localhost",
            "database": "db",
            "username": "u",
            "password_env": "PG_PASSWORD",
            field: payload,
        }
        prelude, expr = engine_url_parts(info)
        # The whole statement must compile with the payload inert inside a literal…
        compile("\n".join([*prelude, f"import os\nx = {expr}"]), "<test>", "exec")
        # …and the dangerous tokens must not appear as live code (only inside repr).
        assert "__import__" not in expr.replace(repr(payload), "")
        assert "system(" not in expr.replace(repr(payload), "")


def test_sql_codegen_password_is_passed_to_url_create_not_string_interpolated() -> None:
    """The secret must reach URL.create as a keyword argument (so SQLAlchemy
    percent-encodes it) rather than being spliced into a raw URL string, where a
    password with URL metacharacters (@ / :) could redirect the connection."""
    from app.engine.sql_codegen import engine_url_parts

    info = {"provider": "postgresql", "host": "localhost", "database": "db", "username": "u"}
    _, expr = engine_url_parts({**info, "password_env": "PG_PASSWORD"})
    assert expr.startswith("URL.create(")
    assert "password=os.environ['PG_PASSWORD']" in expr
    # No hand-built "user:password@host" authority section anywhere.
    assert "@" not in expr


async def test_export_python_incomplete_graph_is_400(client: AsyncClient) -> None:
    ds = await _upload(client)
    # No output node -> invalid for export.
    graph = {
        "nodes": [
            {"id": "in1", "type": "fileInput", "data": {"config": {"dataset_id": ds["id"]}}},
        ],
        "edges": [],
    }
    flow = await _create_flow(client, graph)
    r = await client.post(f"/api/flows/{flow['id']}/export/python")
    assert r.status_code == 400
