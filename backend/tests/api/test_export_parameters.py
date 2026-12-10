"""Export of parameterized flows: parameters render as real variables, the script
stays valid Python, and malformed specs are rejected at save time.
"""

import ast
import io
import json
from typing import Any

import pandas as pd
import pytest
from httpx import AsyncClient


async def _upload(client: AsyncClient) -> dict:
    buf = io.BytesIO()
    pd.DataFrame([{"v": 1}, {"v": 2}, {"v": 3}]).to_csv(buf, index=False)
    r = await client.post("/api/datasets/upload", files={"file": ("nums.csv", buf.getvalue(), "text/csv")})
    assert r.status_code == 201, r.text
    return r.json()


def _graph(dataset_id: str) -> dict[str, Any]:
    return {
        "parameters": [
            {"name": "keep", "type": "integer", "default": 2, "description": "rows kept"},
            {"name": "out", "type": "string", "default": "result.csv"},
        ],
        "nodes": [
            {"id": "in1", "type": "fileInput", "data": {"config": {"dataset_id": dataset_id}}},
            {"id": "lim", "type": "limitRows", "data": {"config": {"n": "{{ keep }}"}}},
            {"id": "out1", "type": "fileOutput", "data": {"config": {"path": "{{ out }}"}}},
        ],
        "edges": [
            {"id": "e1", "source": "in1", "target": "lim"},
            {"id": "e2", "source": "lim", "target": "out1"},
        ],
    }


async def _create_flow(client: AsyncClient, graph: dict) -> dict:
    r = await client.post("/api/flows", json={"name": "f", "graph_json": graph})
    assert r.status_code == 201, r.text
    return r.json()


async def test_export_renders_parameters_as_variables(client: AsyncClient) -> None:
    ds = await _upload(client)
    flow = await _create_flow(client, _graph(ds["id"]))

    body = (await client.post(f"/api/flows/{flow['id']}/export/python")).json()

    for script in (body["code"], body["polars"], body["polars_lazy"]):
        # The parameters block defines the variables...
        assert "# Flow parameters" in script
        assert "keep = 2  # rows kept" in script
        assert "out = 'result.csv'" in script
        # ...and the body references them rather than inlining literals.
        assert ".head(keep)" in script
        assert "(out" in script  # to_csv(out, ...) / write_csv(out)
        # Every exported script must be valid Python.
        compile(script, "<export>", "exec")


@pytest.mark.parametrize(
    ("name", "title"),
    [
        ("Sales\n![preview](image.png)", r"# Sales \!\[preview\]\(image\.png\)"),
        ('<img src="image.png">', r"# \<img src\=\"image\.png\"\>"),
        (r"A\B & [C]", r"# A\\B \& \[C\]"),
        ("North\r*Draft*", r"# North \*Draft\*"),
    ],
)
async def test_notebook_export_keeps_flow_name_literal(client: AsyncClient, name: str, title: str) -> None:
    dataset = await _upload(client)
    response = await client.post("/api/flows", json={"name": name, "graph_json": _graph(dataset["id"])})
    assert response.status_code == 201, response.text
    flow = response.json()
    response = await client.post(f"/api/flows/{flow['id']}/export/python?include_notebooks=true")
    assert response.status_code == 200, response.text
    for field in ("notebook", "notebook_polars", "notebook_polars_lazy"):
        cells = json.loads(response.json()[field])["cells"]
        assert cells[0]["cell_type"] == "markdown"
        assert "".join(cells[0]["source"]) == title


@pytest.mark.parametrize("separator", ["\n", "\r", "\r\n", "\0"])
async def test_export_parameter_description_remains_inert(client: AsyncClient, separator: str) -> None:
    ds = await _upload(client)
    graph = _graph(ds["id"])
    graph["parameters"][0]["description"] = f"rows kept{separator}description_marker = 999"
    flow = await _create_flow(client, graph)
    response = await client.post(f"/api/flows/{flow['id']}/export/python?include_notebooks=true")
    assert response.status_code == 200, response.text
    body = response.json()
    for script_field, notebook_field in (
        ("code", "notebook"),
        ("polars", "notebook_polars"),
        ("polars_lazy", "notebook_polars_lazy"),
    ):
        script = body[script_field]
        tree = ast.parse(script)
        assert not any(isinstance(node, ast.Name) and node.id == "description_marker" for node in ast.walk(tree))
        assert "description_marker = 999" in script
        for cell in json.loads(body[notebook_field])["cells"]:
            if cell["cell_type"] == "code":
                tree = ast.parse("".join(cell["source"]))
                assert not any(
                    isinstance(node, ast.Name) and node.id == "description_marker" for node in ast.walk(tree)
                )


@pytest.mark.parametrize("separator", ["\n", "\r", "\0"])
async def test_export_drop_nulls_subset_is_only_interpreted_as_data(client: AsyncClient, separator: str) -> None:
    ds = await _upload(client)
    graph = _graph(ds["id"])
    subset = f"line one{separator}line two"
    graph["nodes"][1] = {"id": "lim", "type": "dropNulls", "data": {"config": {"how": "all", "subset": subset}}}
    flow = await _create_flow(client, graph)
    response = await client.post(f"/api/flows/{flow['id']}/export/python")
    assert response.status_code == 200, response.text
    body = response.json()
    for field in ("polars", "polars_lazy"):
        tree = ast.parse(body[field])
        columns = [node.iter for node in ast.walk(tree) if isinstance(node, ast.comprehension)]
        assert any(isinstance(node, ast.Constant) and node.value == subset for node in columns)


async def test_numeric_node_parameter_renders_as_variable_not_fallback(client: AsyncClient) -> None:
    # roundNumbers' codegen used to coerce decimals with int(), raising on a
    # parameter reference and silently stripping ALL parameterization from the
    # script. It must now render the reference as a variable and keep the block.
    ds = await _upload(client)
    graph = {
        "parameters": [
            {"name": "keep", "type": "integer", "default": 2},
            {"name": "ndp", "type": "integer", "default": 1},
        ],
        "nodes": [
            {"id": "in1", "type": "fileInput", "data": {"config": {"dataset_id": ds["id"]}}},
            {"id": "lim", "type": "limitRows", "data": {"config": {"n": "{{ keep }}"}}},
            {"id": "rnd", "type": "roundNumbers", "data": {"config": {"columns": ["v"], "decimals": "{{ ndp }}"}}},
            {"id": "out1", "type": "fileOutput", "data": {"config": {}}},
        ],
        "edges": [
            {"id": "e1", "source": "in1", "target": "lim"},
            {"id": "e2", "source": "lim", "target": "rnd"},
            {"id": "e3", "source": "rnd", "target": "out1"},
        ],
    }
    flow = await _create_flow(client, graph)
    body = (await client.post(f"/api/flows/{flow['id']}/export/python")).json()

    for script in (body["code"], body["polars"], body["polars_lazy"]):
        assert "# Flow parameters" in script  # not stripped by a fallback
        assert "ndp = 1" in script
        assert "keep = 2" in script
        assert ".round({'v': ndp})" in script or ".round(ndp)" in script  # the parameter reference, not the literal 1
        assert ".head(keep)" in script
        compile(script, "<export>", "exec")


async def test_keyword_parameter_name_rejected_at_save(client: AsyncClient) -> None:
    graph = {
        "parameters": [{"name": "class", "type": "integer", "default": 1}],
        "nodes": [{"id": "in1", "type": "fileInput", "data": {"config": {}}}],
        "edges": [],
    }
    r = await client.post("/api/flows", json={"name": "kw", "graph_json": graph})
    assert r.status_code == 400, r.text


async def test_malformed_parameters_rejected_at_save(client: AsyncClient) -> None:
    # Duplicate parameter name.
    graph = {
        "parameters": [{"name": "x", "default": 1}, {"name": "x", "default": 2}],
        "nodes": [{"id": "in1", "type": "fileInput", "data": {"config": {}}}],
        "edges": [],
    }
    r = await client.post("/api/flows", json={"name": "bad", "graph_json": graph})
    assert r.status_code == 400, r.text


async def test_bad_default_type_rejected_at_save(client: AsyncClient) -> None:
    graph = {
        "parameters": [{"name": "n", "type": "integer", "default": "not-a-number"}],
        "nodes": [{"id": "in1", "type": "fileInput", "data": {"config": {}}}],
        "edges": [],
    }
    r = await client.post("/api/flows", json={"name": "bad", "graph_json": graph})
    assert r.status_code == 400, r.text
