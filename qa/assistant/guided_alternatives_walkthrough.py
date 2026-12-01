"""Verify guided OpenCode alternatives in the built editor, with simulated inference."""

import argparse
import os
import re
import subprocess
import sys
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory

from editor_smoke import KEY, ROOT, check_csv, fixture_env, serve
from playwright.sync_api import expect, sync_playwright
from walkthrough_checks import check_profile, check_setting_change, check_turn

MODEL = "minimax-m3"
INPUT = "city_units.csv"
CSV = b"city,units\nRome,4\nOslo,9\nLima,6\nOslo,3\nRome,1\nLima,1\n"
EXPECTED = [{"city": "Oslo", "units": "12"}, {"city": "Lima", "units": "7"}]


def walkthrough(page, base, work, backend_python, screenshots):
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.on("console", lambda message: errors.append(message.text) if message.type == "error" else None)
    api = page.request

    def get(path):
        response = api.get(base + "/api" + path)
        assert response.ok, (path, response.status)
        return response.json()

    check_profile(get, "opencode", MODEL)
    dataset = api.post(
        base + "/api/datasets/upload",
        multipart={"file": {"name": INPUT, "mimeType": "text/csv", "buffer": CSV}},
    )
    assert dataset.ok, dataset.status
    dataset = dataset.json()
    blank = {"nodes": [], "edges": []}
    flow = api.post(
        base + "/api/flows",
        data={"name": "City totals", "project_id": dataset["project_id"], "graph_json": blank},
    )
    assert flow.ok, flow.status
    path = "/flows/" + flow.json()["id"]
    activity = "/assistant" + path + "/activity"

    def snapshot():
        return get(path), get(activity)["entries"], get("/runs")

    print("STAGE guided proposals and desktop keyboard comparison", flush=True)
    page.goto(base + path)
    assistant = page.get_by_role("button", name="Assistant", exact=True)
    assistant.click()
    panel = page.get_by_role("dialog", name="Flow assistant")
    activity_tab = panel.get_by_role("tab", name="Activity")
    apply = panel.get_by_role("button", name="Apply and save")

    def propose(question):
        state = snapshot()
        panel.get_by_label("Request", exact=True).fill(question)
        with page.expect_response(
            lambda response: (
                response.url == base + "/api/assistant" + path + "/turn" and response.request.method == "POST"
            )
        ) as turn:
            panel.get_by_role("button", name="Create proposal").click()
        check_turn(turn.value, state, snapshot)
        reply = turn.value.json()
        assert reply.get("proposal"), "No guided proposal was offered."
        expect(apply).to_be_enabled()
        return reply["delta"]

    def save_proposal():
        apply.press("Enter")
        expect(page.get_by_role("status", name="Saved")).to_contain_text("Proposal applied to the flow.")

    activity_tab.click()
    expect(panel.get_by_text("No saved changes yet")).to_be_visible()
    panel.get_by_role("tab", name="Conversation").click()
    panel.get_by_label("Input dataset", exact=True).select_option(dataset["id"])
    options = panel.get_by_role("group", name="Compare proposals")
    before = snapshot()
    assert before[0]["graph_json"] == blank and before[1:] == ([], [])
    for quantity, count in (("two cities", 2), ("one city", 1)):
        delta = propose(f"Sum units by city, sort largest first and keep {quantity}.")
        limit = next(node for node in delta["added"] if node["type"] == "limitRows")
        assert limit["data"]["config"]["n"] == count
        if count == 2:
            expect(options).to_have_count(0)

    first = options.get_by_role("radio", name=re.compile(r"^Option 1.*keep two cities"))
    second = options.get_by_role("radio", name=re.compile(r"^Option 2.*keep one city"))
    expect(first).to_have_accessible_name(re.compile(r"Limit Rows.*2 rows"))
    expect(second).to_have_accessible_name(re.compile(r"Limit Rows.*1 rows?"))
    expect(second).to_be_checked()
    second.press("ArrowUp")
    expect(first).to_be_focused()
    expect(first).to_be_checked()
    assert snapshot() == before
    if screenshots:
        comparison_image = options.screenshot(animations="disabled")
    page.set_viewport_size({"width": 390, "height": 844})
    first.scroll_into_view_if_needed()
    expect(first).to_be_in_viewport()
    assert panel.evaluate("element => element.scrollWidth <= element.clientWidth")
    page.set_viewport_size({"width": 1280, "height": 840})
    save_proposal()
    panel.get_by_role("button", name="Close assistant").press("Enter")
    expect(panel).to_have_count(0)
    expect(page.locator(".react-flow__node")).to_have_count(5)

    saved, events, runs = snapshot()
    assert len(events) == 1 and events[0]["source"] == "build" and not runs
    graph = saved["graph_json"]
    types = ["fileInput", "groupByAggregate", "sortRows", "limitRows", "fileOutput"]
    nodes = {node["type"]: node for node in graph["nodes"]}
    assert set(nodes) == set(types) and len(graph["nodes"]) == len(types)
    assert len(graph["edges"]) == len(types) - 1
    assert {(edge["source"], edge["target"]) for edge in graph["edges"]} == {
        (nodes[source]["id"], nodes[target]["id"]) for source, target in zip(types[:-1], types[1:], strict=True)
    }
    assert nodes["fileInput"]["data"]["config"]["dataset_id"] == dataset["id"]
    assert nodes["groupByAggregate"]["data"]["config"] == {"group_by": ["city"], "aggregations": {"units": "sum"}}
    assert nodes["sortRows"]["data"]["config"] == {"columns": ["units"], "ascending": False}
    assert nodes["limitRows"]["data"]["config"]["n"] == 2
    output = nodes["fileOutput"]

    print("STAGE real pipeline and standalone pandas export", flush=True)
    page.get_by_role("button", name="Export", exact=True).click()
    export = page.get_by_role("dialog", name="Generated code")
    code = export.get_by_role("tabpanel", name="pandas").locator("pre code")
    expect(code).to_be_visible()
    standalone = work / "export"
    standalone.mkdir()
    (standalone / INPUT).write_bytes(CSV)
    script = standalone / "city_totals.py"
    script.write_text(code.inner_text(), encoding="utf-8")
    page.keyboard.press("Escape")
    expect(export).to_have_count(0)
    subprocess.run([str(backend_python), "-I", str(script)], cwd=standalone, check=True, timeout=45)
    check_csv(standalone / (output["data"]["config"]["dataset_name"] + ".csv"), EXPECTED)

    page.get_by_role("button", name="Run", exact=True).click()
    page.wait_for_url(re.compile(r"/runs/[^/]+$"), timeout=60000)
    run = get("/runs/" + page.url.rsplit("/", 1)[1])
    assert run["status"] == "success"
    page.locator(f'.react-flow__node-runNode[data-id="{output["id"]}"]').click()
    with page.expect_download() as download:
        page.get_by_role("button", name="Download output").click()
    check_csv(download.value.path(), EXPECTED)

    print("STAGE save an updated limit and review both saved changes on mobile", flush=True)
    page.goto(base + path)
    assistant.click()
    delta = propose("Change the existing Limit Rows step to keep one city.")
    one_city = deepcopy(graph)
    limit = next(node for node in one_city["nodes"] if node["type"] == "limitRows")
    limit["data"]["config"]["n"] = 1
    assert delta["changed"] == [limit] and not delta["added"]
    save_proposal()
    edited, changes, _ = snapshot()
    assert edited["graph_json"] == one_city and len(changes) == 2 and changes[1] == events[0]
    page.reload()
    assistant.click()
    activity_tab.click()
    expect(panel.get_by_role("heading", name="Saved changes")).to_be_visible()
    page.set_viewport_size({"width": 390, "height": 844})
    summary_text = re.compile(r"^View steps \(\d+\)$")
    change = panel.get_by_role("listitem").filter(has=page.get_by_role("heading", name="1 updated setting", exact=True))
    change.get_by_text(summary_text).press("Enter")
    check_setting_change(
        change.get_by_role("list", name="Saved change steps"), "Limit Rows", "Number of rows", "2", "1"
    )
    if screenshots:
        steps_image = change.screenshot(animations="disabled")
    change.get_by_role("button", name="Preview reversal").press("Enter")
    preview = panel.get_by_role("region", name="Reversal preview")
    inverse = preview.get_by_role("list", name="Reversal steps")
    check_setting_change(inverse, "Limit Rows", "Number of rows", "1", "2")
    assert get(path)["graph_json"] == one_city
    preview.get_by_role("button", name="Confirm reversal").press("Enter")
    expect(preview).to_have_count(0)
    assert get(path)["graph_json"] == graph
    changes = get(activity)["entries"]
    assert len(changes) == 3 and changes[0]["reverses"] == changes[1]["id"]

    creation = panel.get_by_role("listitem").filter(has=page.get_by_role("heading", name=re.compile(r"^5 new nodes")))
    steps_summary = creation.get_by_text(summary_text)
    saved_steps = creation.get_by_role("list", name="Saved change steps")
    expect(saved_steps).to_have_count(0)
    steps_summary.press("Enter")
    expect(saved_steps.get_by_role("listitem")).to_have_count(len(graph["nodes"]) + len(graph["edges"]))
    expect(saved_steps).to_contain_text("Group By Aggregate")
    expect(saved_steps).to_contain_text("Limit Rows")
    assert panel.evaluate("element => element.scrollWidth <= element.clientWidth")
    steps_summary.press("Space")
    expect(saved_steps).to_have_count(0)

    preview_button = creation.get_by_role("button", name="Preview reversal")
    preview_button.press("Enter")
    expect(preview.get_by_role("heading", name="Review reversal")).to_be_focused()
    expect(inverse).to_contain_text(re.compile(r"Remove\s*Group By Aggregate"))
    expect(inverse).to_contain_text(re.compile(r"Disconnect\s*Sort Rows.*Limit Rows"))
    assert get(path)["graph_json"] == graph and get(activity)["entries"] == changes
    preview.get_by_role("button", name="Cancel reversal").press("Enter")
    expect(preview_button).to_be_focused()
    assert get(path)["graph_json"] == graph and get(activity)["entries"] == changes

    preview_button.press("Enter")
    preview.get_by_role("button", name="Confirm reversal").press("Enter")
    expect(panel.get_by_text("Reversal saved to activity.")).to_be_visible()
    expect(creation.get_by_text("Already reverted")).to_be_visible()
    restored, history, runs = snapshot()
    assert restored["graph_json"] == blank and [entry["source"] for entry in history] == [
        "revert",
        "revert",
        "build",
        "build",
    ]
    assert history[0]["reverses"] == events[0]["id"] and len(runs) == 1 and runs[0]["id"] == run["id"]
    assert not errors, errors
    if screenshots:
        screenshots.mkdir(parents=True, exist_ok=True)
        (screenshots / "assistant-proposal-options.png").write_bytes(comparison_image)
        (screenshots / "assistant-saved-steps.png").write_bytes(steps_image)
    print("PASS earlier option ran and both CSVs matched. Mobile reversal restored the blank graph. Console clean.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--backend-python", type=Path, default=Path(sys.executable))
    parser.add_argument("--screenshots", type=Path, help="Save the comparison and expanded Activity to this directory.")
    args = parser.parse_args()
    python = args.backend_python.resolve()
    dist = ROOT / "frontend/dist"
    if not (dist / "index.html").is_file():
        parser.error("Build frontend/dist first.")
    with TemporaryDirectory(prefix="ciaren-guided-qa-") as temp:
        work = Path(temp)
        env = fixture_env(work)
        env.update(
            CIAREN_DATA_DIR=str(work / "data"),
            CIAREN_FRONTEND_DIST=str(dist),
            CIAREN_ASSISTANT_PROVIDER="opencode",
            CIAREN_ASSISTANT_OPENCODE_MODEL=MODEL,
            CIAREN_ASSISTANT_OPENCODE_KEY_SOURCE="env",
            CIAREN_ASSISTANT_OPENCODE_API_KEY=KEY,
        )
        with serve(work, env, python) as base, sync_playwright() as playwright:
            browser = playwright.chromium.launch(executable_path=os.environ.get("CIAREN_TEST_CHROMIUM"))
            try:
                context = browser.new_context(viewport={"width": 1280, "height": 840}, reduced_motion="reduce")
                page = context.new_page()
                page.set_default_timeout(15000)
                walkthrough(page, base, work, python, args.screenshots)
            finally:
                browser.close()


if __name__ == "__main__":
    main()
