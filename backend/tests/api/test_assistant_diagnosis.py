"""Diagnose explains the latest failed run from its stored results, and only codes and refs reach the provider."""

from unittest.mock import AsyncMock

import pytest

from app.core.config import get_settings
from app.db.models.run import FlowRun
from app.services import assistant_provider
from app.services.assistant_diagnosis import diagnose

pytestmark = pytest.mark.usefixtures("structured_planner")

ROW = "private-row-sentinel"
ORDERS = f"order_id,status,revenue\n1,completed,5\n2,{ROW},7\n".encode()
RENAMED = f"order_id,order_status,revenue\n1,completed,5\n2,{ROW},7\n".encode()
# What each engine stores for a Filter Rows column the new version lacks.
STORED = {
    "pandas": "'status'",
    "polars": 'unable to find column "status"; valid columns: ["order_id", "order_status", "revenue"]',
}
FIX = 'In the Filter Rows node "Completed orders", change the column status to order_status. Change no other node.'


@pytest.fixture
def enabled(client, monkeypatch):
    monkeypatch.setattr(get_settings(), "ASSISTANT_PROVIDER", "openai")
    assistant_provider._turns.clear()


def renamed_flow(dataset_id: str, branched: bool) -> dict:
    nodes = [
        {"id": "in", "type": "fileInput", "data": {"label": "Orders", "config": {"dataset_id": dataset_id}}},
        {
            "id": "keep",
            "type": "filterRows",
            "data": {
                "label": "Completed orders",
                "config": {"column": "status", "operator": "==", "value": "completed"},
            },
        },
        {"id": "out", "type": "fileOutput", "data": {"config": {}}},
    ]
    edges = [{"id": "a", "source": "in", "target": "keep"}, {"id": "b", "source": "keep", "target": "out"}]
    if branched:
        # A step outside the structured planner sends Diagnose to the read-only triage.
        nodes.append({"id": "fill", "type": "fillNulls", "data": {"config": {"strategy": "constant", "value": 0}}})
        edges.append({"id": "c", "source": "in", "target": "fill"})
    return {"nodes": nodes, "edges": edges}


@pytest.mark.parametrize("frame_engine", ["pandas", "polars"])
@pytest.mark.parametrize("branched", [False, True], ids=["planner", "triage"])
@pytest.mark.parametrize("share_names", [False, True])
async def test_renamed_column_names_node_column_and_fix(
    client, enabled, monkeypatch, frame_engine, branched, share_names
):
    orders = (await client.post("/api/datasets/upload", files={"file": ("orders.csv", ORDERS)})).json()
    assert (await client.post("/api/datasets/upload", files={"file": ("orders.csv", RENAMED)})).status_code == 201
    graph = renamed_flow(orders["id"], branched)
    flow = (await client.post("/api/flows", json={"name": "Orders", "graph_json": graph})).json()
    run = (await client.post(f"/api/flows/{flow['id']}/runs", json={"engine": frame_engine})).json()
    # The run records the failing node and the columns its input had.
    assert run["status"] == "failed" and run["error_message"] == STORED[frame_engine]
    results = {r["node_id"]: r for r in run["node_results"]}
    assert results["keep"]["status"] == "failed" and results["in"]["columns"] == ["order_id", "order_status", "revenue"]

    complete = AsyncMock(return_value={"check": "schema"} if branched else {})
    monkeypatch.setattr(assistant_provider, "complete", complete)
    body = {
        "mode": "diagnose",
        "provider": "openai",
        "question": "Why did the last run fail?",
        "revision": flow["updated_at"],
        "graph": flow["graph_json"],
        "share_names": share_names,
    }
    reply = await client.post(f"/api/assistant/flows/{flow['id']}/turn", json=body)
    assert reply.status_code == 200, reply.text
    reply = reply.json()
    diagnosis = reply["diagnosis"]
    assert diagnosis["kind"] == "missing_column"
    assert (diagnosis["node_id"], diagnosis["node_label"], diagnosis["node_type"]) == (
        "keep",
        "Completed orders",
        "Filter Rows",
    )
    assert (diagnosis["missing_column"], diagnosis["closest_column"]) == ("status", "order_status")
    assert diagnosis["columns"] == ["order_id", "order_status", "revenue"]
    # The input follows the latest version; version 1 still has the column.
    assert diagnosis["next_step"] == (
        "Change the Filter Rows column from status to order_status. Or pin Orders to version 1, which has status."
    )
    assert "Completed orders failed." in reply["message"] and "proposal" not in reply
    assert reply["suggestions"] == [{"label": "Use order_status", "action": "build_request", "target": FIX}]
    assert diagnosis.get("advice", None) == (
        "Inspect the upstream column types in the local preview, then compare the failing node's columns."
        if branched
        else None
    )

    sent = repr(complete.await_args.args[2])
    facts = complete.await_args.args[2]["failure" if branched else "last_failure"]
    # The node ref is its canvas index; the suggested column is a ref into the schema sent.
    assert facts["category"] == "schema" and facts["kind"] == "missing_column"
    assert (facts["node"], facts["node_type"]) == (1, "filterRows")
    assert facts["suggested_column"] == (None if branched else 1)
    # pandas stores only the quoted name, which repr shows the same way once names are shared.
    raw = [] if share_names and frame_engine == "pandas" else [STORED[frame_engine]]
    for private in (*raw, "unable to find", "valid columns", "Completed orders", ROW, "completed", orders["id"]):
        assert private not in sent
    assert ("status" in sent) is share_names


async def test_pinned_input_suggests_update_to_latest(client, enabled, monkeypatch):
    orders = (await client.post("/api/datasets/upload", files={"file": ("orders.csv", ORDERS)})).json()
    await client.post("/api/datasets/upload", files={"file": ("orders.csv", RENAMED)})
    graph = renamed_flow(orders["id"], branched=True)
    graph["nodes"][0]["data"]["config"]["dataset_version"] = 1
    graph["nodes"][1]["data"]["config"]["column"] = "order_status"
    flow = (await client.post("/api/flows", json={"name": "Pinned", "graph_json": graph})).json()
    assert (await client.post(f"/api/flows/{flow['id']}/runs", json={})).json()["status"] == "failed"
    monkeypatch.setattr(assistant_provider, "complete", AsyncMock(return_value={}))
    body = {
        "mode": "diagnose",
        "provider": "openai",
        "question": "Why?",
        "revision": flow["updated_at"],
        "graph": flow["graph_json"],
    }
    reply = (await client.post(f"/api/assistant/flows/{flow['id']}/turn", json=body)).json()
    assert reply["diagnosis"]["next_step"] == (
        "Change the Filter Rows column from order_status to status. "
        "Or select Update to latest on Orders: version 2 has order_status."
    )


@pytest.mark.parametrize(
    "node_type, error, results, kind",
    [
        # pandas, then Polars, wording for each kind.
        ("castDtypes", "could not convert string to float: 'a'", True, "type_cast"),
        (
            "castDtypes",
            "conversion from `str` to `f64` failed in column 'revenue' for 1 out of 1 values",
            True,
            "type_cast",
        ),
        ("parseDates", 'time data "2025-13-45" doesn\'t match format "%Y-%m-%d", at position 0.', True, "date_parse"),
        (
            "parseDates",
            "conversion from `str` to `date` failed in column 'day' for 1 out of 1 values",
            True,
            "date_parse",
        ),
        ("join", "You are trying to merge on int64 and object columns for key 'order_id'.", True, "join_key_type"),
        (
            "join",
            "datatypes of join keys don't match - `order_id`: i64 on left does not match `order_id`: str",
            True,
            "join_key_type",
        ),
        ("castDtypes", "Cannot convert non-finite values (NA or inf) to integer", True, "arithmetic"),
        ("calculatedColumn", "division by zero", True, "arithmetic"),
        ("fileInput", "No columns to parse from file", True, "empty_input"),
        ("fileInput", "empty data from bytes", True, "empty_input"),
        (
            "filterExpression",
            "\"None of [Index(['status'], dtype='object')] are in the [columns]\"",
            True,
            "missing_column",
        ),
        # A column whose name reads like another kind's wording is still a missing column.
        ("filterRows", "'status time limit'", True, "missing_column"),
        ("pythonTransform", "name 'frame' is not defined", True, "python_transform"),
        ("sqlInput", 'connection to server at "db" failed: password authentication failed', True, "connection"),
        ("fileInput", "Dataset version 'synthetic-dataset:3' not found", False, "input_unavailable"),
        ("fileInput", "Run exceeded the 30s time limit and was abandoned.", False, "timeout"),
        ("fileInput", "Run was interrupted before it finished.", False, "timeout"),
        ("fileInput", "fileInput requires dataset_id.", False, "invalid_config"),
        ("fileInput", ROW, False, "unknown"),
    ],
)
async def test_failure_kinds(db_session, node_type, error, results, kind):
    configs = {
        "join": {"on": "order_id", "how": "inner"},
        "filterExpression": {"expression": "status == 'completed'"},
        "filterRows": {"column": "status time limit", "operator": "notnull"},
        "fileInput": {"dataset_id": "synthetic-dataset", "dataset_version": 3},
    }
    nodes = [
        {"id": "up", "type": "csvInput", "data": {"config": {"dataset_id": "upstream"}}},
        {"id": "step", "type": node_type, "data": {"label": "Step", "config": configs.get(node_type, {})}},
    ]
    graph = {"nodes": nodes, "edges": [{"id": "e", "source": "up", "target": "step"}]}
    node_results = [
        {"node_id": "up", "type": "csvInput", "status": "success", "columns": ["order_id", "order_status"]},
        {"node_id": "step", "type": node_type, "status": "failed", "columns": [], "error": error},
    ]
    run = FlowRun(
        flow_id="synthetic",
        status="failed",
        error_message=error,
        graph_snapshot_json=graph,
        node_results_json=node_results if results else None,
    )
    found = await diagnose(db_session, "project", run, nodes)
    assert found.kind == kind
    # A located failure points at the step, or at the input whose dataset is unavailable.
    expected = "step" if results else ("step" if kind == "input_unavailable" else None)
    assert found.node_id == expected
    shown = repr(found.reply()) + found.message()
    assert ROW not in shown and (kind == "missing_column" or "order_id" not in shown)
    if kind == "missing_column":
        name = configs[node_type].get("column", "status")
        assert (found.missing, found.closest) == (name, "order_status" if name == "status" else None)
