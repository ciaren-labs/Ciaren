"""Diagnose explains the latest failed run from its stored results, and only codes and refs reach the provider."""

from unittest.mock import AsyncMock

import pytest

from app.core.config import get_settings
from app.db.models.run import FlowRun
from app.services import assistant_agent, assistant_provider, assistant_scope
from app.services.assistant_diagnosis import diagnose
from app.services.assistant_service import AssistantService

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


@pytest.mark.parametrize(
    "tools, branched", [(False, False), (False, True), (True, True)], ids=["planner", "triage", "agent"]
)
async def test_fix_request_changes_only_the_failing_column_without_a_model(
    client, enabled, monkeypatch, tools, branched
):
    """Diagnose's "Use <column>" request is served from the diagnosis itself: no model call,
    and only the failing node's column setting changes."""
    orders = (await client.post("/api/datasets/upload", files={"file": ("orders.csv", ORDERS)})).json()
    await client.post("/api/datasets/upload", files={"file": ("orders.csv", RENAMED)})
    flow = (
        await client.post("/api/flows", json={"name": "Orders", "graph_json": renamed_flow(orders["id"], branched)})
    ).json()
    assert (await client.post(f"/api/flows/{flow['id']}/runs", json={})).json()["status"] == "failed"
    monkeypatch.setattr(assistant_scope, "tool_calling", lambda provider: tools)
    complete = AsyncMock(side_effect=AssertionError("no model call"))
    monkeypatch.setattr(assistant_provider, "complete", complete)
    monkeypatch.setattr(assistant_agent, "run", AsyncMock(side_effect=AssertionError("no agent run")))
    body = {
        "mode": "build",
        "provider": "openai",
        "question": FIX,
        "revision": flow["updated_at"],
        "graph": flow["graph_json"],
    }
    reply = await client.post(f"/api/assistant/flows/{flow['id']}/turn", json=body)
    assert reply.status_code == 200, reply.text
    reply = reply.json()
    assert "proposal" in reply, reply
    delta = reply["delta"]
    assert [n["id"] for n in delta["changed"]] == ["keep"]
    assert delta["changed"][0]["data"]["config"] == {"column": "order_status", "operator": "==", "value": "completed"}
    assert (delta["added"], delta["connected"], delta["disconnected"], delta.get("removed")) == ([], [], [], None)
    complete.assert_not_awaited()
    # Applied, the flow runs again on the renamed input.
    url = f"/api/assistant/flows/{flow['id']}"
    assert (await client.post(url + "/apply", json={"proposal": reply["proposal"]})).status_code == 200
    assert (await client.post(f"/api/flows/{flow['id']}/runs", json={})).json()["status"] == "success"


@pytest.mark.parametrize("case", ["edited_request", "column_already_changed"])
async def test_other_fix_shaped_requests_go_to_the_model(client, enabled, monkeypatch, case):
    """Only the exact request for a column setting that still holds the missing column is
    served locally; anything else takes the normal Build route."""
    orders = (await client.post("/api/datasets/upload", files={"file": ("orders.csv", ORDERS)})).json()
    await client.post("/api/datasets/upload", files={"file": ("orders.csv", RENAMED)})
    flow = (
        await client.post("/api/flows", json={"name": "Orders", "graph_json": renamed_flow(orders["id"], True)})
    ).json()
    assert (await client.post(f"/api/flows/{flow['id']}/runs", json={})).json()["status"] == "failed"
    question = FIX
    if case == "edited_request":
        question = FIX.replace("to order_status", "to revenue")
    else:
        graph = flow["graph_json"]
        graph["nodes"][1]["data"]["config"]["column"] = "order_status"
        flow = (await client.put(f"/api/flows/{flow['id']}", json={"graph_json": graph})).json()
    monkeypatch.setattr(assistant_scope, "tool_calling", lambda provider: True)
    agent = AsyncMock(return_value={"message": "agent"})
    monkeypatch.setattr(AssistantService, "_tool_turn", agent)
    body = {
        "mode": "build",
        "provider": "openai",
        "question": question,
        "revision": flow["updated_at"],
        "graph": flow["graph_json"],
    }
    reply = await client.post(f"/api/assistant/flows/{flow['id']}/turn", json=body)
    assert reply.status_code == 200, reply.text
    assert reply.json() == {"message": "agent"}
    agent.assert_awaited_once()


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
    "label, named",
    [("Keep ids", "Keep ids (Select Columns)"), ("", "Select Columns")],
)
async def test_column_dropped_upstream_points_at_that_node(client, enabled, monkeypatch, label, named):
    orders = (await client.post("/api/datasets/upload", files={"file": ("orders.csv", ORDERS)})).json()
    await client.post("/api/datasets/upload", files={"file": ("orders.csv", ORDERS)})
    graph = renamed_flow(orders["id"], branched=True)
    graph["nodes"].append(
        {"id": "pick", "type": "selectColumns", "data": {"label": label, "config": {"columns": ["order_id"]}}}
    )
    graph["edges"][0] = {"id": "a", "source": "in", "target": "pick"}
    graph["edges"].append({"id": "d", "source": "pick", "target": "keep"})
    flow = (await client.post("/api/flows", json={"name": "Dropped", "graph_json": graph})).json()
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
    # Every version has the column, so no version change is suggested.
    assert reply["diagnosis"]["next_step"] == (
        f"Open the node and choose a column that exists in its input. {named} before this step drops or renames status."
    )


TAG = "󠁉"


@pytest.mark.parametrize(
    "missing, real, shown",
    [
        # Invisible tag characters are stripped from what the card shows.
        ("status", f"order_status{TAG}", "order_status"),
        # A name longer than the card shows is cut, so it cannot be offered as a fix.
        ("a" * 120, "a" * 119 + "b", "a" * 96),
    ],
)
async def test_unsafe_or_truncated_names_offer_no_fix(db_session, missing, real, shown):
    nodes = [
        {"id": "up", "type": "fileInput", "data": {"config": {"dataset_id": "upstream"}}},
        {"id": "step", "type": "filterRows", "data": {"label": f"Keep{TAG}", "config": {"column": missing}}},
    ]
    run = FlowRun(
        flow_id="synthetic",
        status="failed",
        error_message=repr(missing),
        graph_snapshot_json={"nodes": nodes, "edges": [{"id": "e", "source": "up", "target": "step"}]},
        node_results_json=[
            {"node_id": "up", "type": "fileInput", "status": "success", "columns": [real]},
            {"node_id": "step", "type": "filterRows", "status": "failed", "columns": []},
        ],
    )
    found = await diagnose(db_session, "project", run, nodes)
    reply = found.reply()
    assert reply["closest_column"] == shown and reply["columns"] == [shown]
    assert TAG not in repr(reply) + found.message()
    assert found.fix() is None


@pytest.mark.parametrize("broken", ["up", "step"])
async def test_snapshot_nodes_without_settings(db_session, broken):
    nodes = [
        {"id": "up", "type": "fileInput", "data": {"config": {"dataset_id": "upstream"}}},
        {"id": "step", "type": "filterRows", "data": {"label": "Keep", "config": {"column": "status"}}},
    ]
    snapshot = [dict(n) for n in nodes]
    snapshot[[n["id"] for n in snapshot].index(broken)]["data"] = None
    run = FlowRun(
        flow_id="synthetic",
        status="failed",
        error_message="'status'",
        graph_snapshot_json={"nodes": snapshot, "edges": [{"id": "e", "source": "up", "target": "step"}]},
        input_datasets_json=[{"dataset_id": "upstream", "version_number": 1}],
        node_results_json=[
            {"node_id": "up", "type": "fileInput", "status": "success", "columns": ["order_status"]},
            {"node_id": "step", "type": "filterRows", "status": "failed", "columns": []},
        ],
    )
    assert (await diagnose(db_session, "project", run, nodes)).kind == "missing_column"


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
        # A quoted row value never decides the kind.
        ("castDtypes", "could not convert string to float: 'connection lost'", True, "type_cast"),
        ("fileInput", "could not convert string to float: 'timed out'", False, "type_cast"),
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
        {"id": "up", "type": "fileInput", "data": {"config": {"dataset_id": "upstream"}}},
        {"id": "step", "type": node_type, "data": {"label": "Step", "config": configs.get(node_type, {})}},
    ]
    graph = {"nodes": nodes, "edges": [{"id": "e", "source": "up", "target": "step"}]}
    node_results = [
        {"node_id": "up", "type": "fileInput", "status": "success", "columns": ["order_id", "order_status"]},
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
