"""Record the Flow assistant showcase: build, review, change, run, repair, cite and undo.

Simulated mode scripts the provider in fixture_server.py. Paid mode uses direct DeepSeek and
checks every reply against the request; nothing in it is scripted.
"""

import csv
import io
import random
import re
from collections import defaultdict

from playwright.sync_api import expect
from smooth_recording import recording
from walkthrough_checks import Failed, check_profile, check_turn, require

BUILD = (
    "Join orders and customers on customer_id. Keep completed orders from 2025. "
    "Sum revenue by region and order_month, add a bar chart of revenue by region, "
    "and write the result to a CSV."
)
# A retry after an abstention or a limit names the nodes and settings explicitly.
BUILD_EXPLICIT = (
    "Use two File Input nodes for orders and customers, a Join on customer_id, Filter Rows for "
    "status == completed and Filter Rows for order_year == 2025, a Group By Aggregate that sums "
    "revenue by region and order_month, a Bar Chart of revenue by region and a File Output that writes a CSV."
)
REPAIR_EXPLICIT = "In the Filter that keeps completed orders, use order_status instead of status. Change no other node."
RETRY = {"abstained", "needs_choice", "step_limit"}
CHANGE = "Add a Sort Rows step right before the File Output that sorts by revenue, highest first."
CHANGE_EXPLICIT = (
    "Insert one Sort Rows node between the File Output and the node that feeds it. "
    "Sort by the summed revenue column, descending. Change no other node."
)
#: The server's per-turn call limit: a turn may use this many provider calls.
TURN_CALLS = 14
REPAIR = (
    "The orders export renamed status to order_status. Only change the filter that keeps completed orders: "
    "use order_status instead of status. Leave every other node unchanged."
)
GUIDE = "Can I export this flow as Python code?"
REGIONS = ("North", "South", "East", "West")
# showcase_edit.py draws captions and the cursor from the journal; the raw take has neither.
HIDE = """() => ['demo-caption', 'demo-cursor'].forEach(id => document.getElementById(id).style.display = 'none')"""


def fixtures():
    """Synthetic customers and orders, and a later orders export that renames status."""
    rng = random.Random(2025)
    customers = [(f"C{i:02}", f"Customer {i:02}", REGIONS[i % 4]) for i in range(1, 17)]
    weight = {"North": 1.3, "South": 0.8, "East": 1.1, "West": 0.9}
    orders = []
    for i in range(1, 181):
        customer = rng.choice(customers)
        year, month = rng.choice([2024, 2025, 2025]), rng.randint(1, 12)
        rng.randint(1, 28)  # Keeps the synthetic rows stable.
        status = rng.choices(["completed", "cancelled", "pending"], [7, 2, 1])[0]
        revenue = round(rng.randint(150, 900) * weight[customer[2]])
        orders.append((1000 + i, customer[0], year, month, status, revenue))

    def table(header, rows):
        text = io.StringIO()
        writer = csv.writer(text, lineterminator="\n")
        writer.writerow(header)
        writer.writerows(rows)
        return text.getvalue().encode()

    order_header = ["order_id", "customer_id", "order_year", "order_month", "status", "revenue"]
    region = {c[0]: c[2] for c in customers}
    totals = defaultdict(int)
    for _, customer, year, month, status, revenue in orders:
        if status == "completed" and year == 2025:
            totals[region[customer], month] += revenue
    return (
        table(order_header, orders),
        table(["customer_id", "customer_name", "region"], customers),
        table([*order_header[:4], "order_status", "revenue"], orders),
        totals,
    )


def check_output(text, totals):
    """The written CSV holds one row per region and month with the right total, highest first."""
    rows = list(csv.DictReader(io.StringIO(text)))
    require(rows and len(rows) == len(totals), "Output does not have one row per region and month.")
    # The model names the aggregated column; it keeps "revenue" in the name.
    column = next((k for k in rows[0] if "revenue" in k), None)
    require(column is not None, "Output has no revenue column.")
    revenue = [float(r[column]) for r in rows]
    require(sorted(round(v) for v in revenue) == sorted(totals.values()), "Output totals differ from the orders.")
    require(revenue == sorted(revenue, reverse=True), "Output is not sorted by revenue, highest first.")


def repairs_status(node):
    """The status filter now reads order_status: a Filter Rows column, or an expression."""
    config = node["data"]["config"]
    if node["type"] == "filterRows":
        return config.get("column") == "order_status"
    expression = config.get("expression", "")
    return (
        node["type"] == "filterExpression"
        and re.search(r"(?<![\w.])status\b", expression) is None
        and "order_status" in expression
    )


def sort_structure(graph):
    """Settings and position of each Sort node: structure only, no data values or provider text."""
    nodes = {n["id"]: n for n in graph["nodes"]}
    output = next(n["id"] for n in graph["nodes"] if n["type"] == "fileOutput")
    upstream, todo = set(), [output]
    while todo:
        target = todo.pop()
        for e in graph["edges"]:
            if e["target"] == target and e["source"] not in upstream:
                upstream.add(e["source"])
                todo.append(e["source"])
    feeds = {e["source"]: nodes[e["target"]]["type"] for e in graph["edges"]}
    return [
        {
            "type": n["type"],
            "columns": n["data"]["config"].get("columns"),
            "ascending": n["data"]["config"].get("ascending"),
            "on_path_to_output": n["id"] in upstream,
            "feeds": feeds.get(n["id"]),
        }
        for n in graph["nodes"]
        if n["type"] == "sortRows"
    ]


def walkthrough(context, base, provider, model, out, stage, *, debug=False, max_calls=100):
    """``debug`` (simulated only) writes the page text and the failing check to ``out``.
    The take stops before a turn that could take its provider calls past ``max_calls``."""
    try:
        return _walkthrough(context, base, provider, model, out, stage, max_calls)
    except Exception:
        if debug:
            import traceback

            texts = [p.inner_text("body") for p in context.pages]
            (out / "failure.txt").write_text(traceback.format_exc() + "\n\n" + "\n----\n".join(texts), "utf-8")
        raise


def _walkthrough(context, base, provider, model, out, stage, max_calls):
    api = context.request

    def get(path):
        response = api.get(base + "/api" + path)
        require(response.ok, "Local API read failed.")
        return response.json()

    stage("showcase configuration")
    check_profile(get, provider, model)
    stage("showcase fixtures")
    orders_csv, customers_csv, renamed_csv, totals = fixtures()

    def upload(name, data):
        response = api.post(
            base + "/api/datasets/upload",
            multipart={"file": {"name": name, "mimeType": "text/csv", "buffer": data}},
        )
        require(response.ok, "Synthetic CSV upload failed.")
        return response.json()

    orders, customers = upload("orders.csv", orders_csv), upload("customers.csv", customers_csv)
    flow = api.post(base + "/api/flows", data={"name": "Regional revenue", "project_id": orders["project_id"]})
    require(flow.ok, "Blank flow creation failed.")
    path = "/flows/" + flow.json()["id"]
    activity = "/assistant" + path + "/activity"

    def snapshot():
        return get(path), get(activity)["entries"], get("/runs")

    page = context.new_page()
    page.set_default_timeout(20000)
    page.goto(base + path)
    assistant = page.get_by_role("button", name="Assistant", exact=True)
    expect(assistant).to_be_visible()
    page.get_by_role("button", name="Collapse panel").click()
    panel = page.get_by_role("dialog")
    request = panel.get_by_label("Request", exact=True)
    apply = panel.get_by_role("button", name="Apply and save")

    with recording(page, None, out, fit=88.0, max_still=4.0, hold=1.5) as rec:
        page.evaluate(HIDE)
        spent = [0]

        targets = {
            "prompt": request,
            "modes": panel.get_by_role("group", name="Task"),
            "proposal": panel.get_by_role("region", name="Proposed changes").last,
            "flow map": panel.locator(".assistant-map"),
            "apply": apply,
            "usage line": panel.get_by_test_id("assistant-usage").filter(has_not_text="This conversation"),
            "conversation total": panel.get_by_test_id("assistant-usage").filter(has_text="This conversation"),
            "reply": panel.get_by_role("list", name="Conversation").get_by_role("listitem").last,
            "chart": page.locator(".react-flow__node-chartBar"),
            "activity entry": panel.get_by_role("listitem").filter(has_text="1 new node"),
        }

        def scene(name):
            """``name`` is the chapter title in the edited cut."""
            stage("scene: " + name)
            rec.mark(name)
            rec.rects(targets)

        def pause(label, ms):
            rec.caption(label)
            page.wait_for_timeout(ms)

        def click(locator):
            locator.scroll_into_view_if_needed()
            rec.point(locator)
            locator.click()

        def share_names():
            # Build needs column names to map the request; the setting applies to one request.
            share = panel.get_by_label("Include column names in this request")
            if not share.is_visible():
                panel.get_by_text("Data shared with provider", exact=True).click()
            share.check()
            panel.get_by_text("Data shared with provider", exact=True).click()

        def turn(question, action):
            require(spent[0] + TURN_CALLS <= max_calls, f"The next turn could pass the {max_calls}-call cap.")
            if action == "Create proposal":
                share_names()
            click(request)
            with rec.callout("prompt", request, zoom=1.8):
                request.press_sequentially(question, delay=14)
                page.wait_for_timeout(700)
            before = snapshot()
            with rec.fast_forward(0.8, "Thinking"):
                with page.expect_response(
                    lambda r: r.url == base + "/api/assistant" + path + "/turn" and r.request.method == "POST",
                    timeout=150000,
                ) as reply:
                    click(panel.get_by_role("button", name=action, exact=True))
                check_turn(reply.value, before, snapshot)
                page.wait_for_timeout(400)
            body = reply.value.json()
            # ``reason`` is a fixed code (abstained, needs_choice, step_limit...), never provider text.
            spent[0] += body.get("usage", {}).get("calls", 1)
            print(
                f"TURN {action}: calls={body.get('usage', {}).get('calls', '?')} total={spent[0]} "
                f"proposal={'proposal' in body} reason={body.get('reason', '-')}",
                flush=True,
            )
            return body

        def retried(prompts, setup, accept=lambda reply: True):
            """Send the first prompt. After an abstention, a limit, or a proposal ``accept``
            rejects, retry with the next prompt on a reloaded page; the video keeps only the
            last attempt."""
            for prompt in prompts:
                attempt = len(rec.frames)
                setup()
                reply = turn(prompt, "Create proposal")
                failed = accept(reply) is False if reply.get("proposal") else reply.get("reason") in RETRY
                if not failed or prompt == prompts[-1]:
                    return reply
                rec.reload()
                page.evaluate(HIDE)
                expect(assistant).to_be_visible()
                if page.get_by_role("button", name="Collapse panel").count():
                    page.get_by_role("button", name="Collapse panel").click()
                rec.discard_since(attempt)

        def open_panel():
            if not panel.count():
                click(assistant)

        def save():
            entries = len(get(activity)["entries"])
            canvas = page.locator(".react-flow__node")
            before = {node.get_attribute("data-id") for node in canvas.all()}
            click(apply)
            expect(apply).to_have_count(0)
            require(len(get(activity)["entries"]) == entries + 1, "Apply did not save exactly one change.")
            page.wait_for_timeout(700)
            rec.nodes(canvas, before)

        def run_flow(expected):
            run = page.get_by_role("button", name="Run", exact=True)
            click(run)
            with rec.fast_forward(0.6, "Running"):
                page.wait_for_url(re.compile(r"/runs/[^/]+$"), timeout=120000)
                run_id = page.url.rsplit("/", 1)[1]
                for _ in range(600):
                    result = get("/runs/" + run_id)
                    if result["status"] not in ("queued", "pending", "running"):
                        break
                    page.wait_for_timeout(100)
                page.wait_for_timeout(600)
            require(result["status"] == expected, f"Run finished as {result['status']}, expected {expected}.")
            return result

        cost_shown = []

        def show_cost():
            """The total appears once a conversation has two replies; a reload or navigation
            starts a new conversation, so a retried scene can leave it out."""
            total = targets["conversation total"]
            if not cost_shown and total.count():
                scene("See what it cost")
                hold("conversation total", total, 2800, "Total usage for this conversation", zoom=2.4, text=True)
                cost_shown.append(True)

        def hold(name, locator, ms, label=None, zoom=1.0, text=False):
            """Keep ``locator`` still for ``ms`` under a journaled highlight (and zoom); ``text``
            journals its text too."""
            locator.scroll_into_view_if_needed()
            if label:
                rec.caption(label)
            with rec.callout(name, locator, zoom, text):
                page.wait_for_timeout(ms)

        scene("Describe the flow")
        pause("Two CSV files and an empty flow", 1600)

        def build_setup():
            open_panel()
            panel.get_by_label("Input dataset", exact=True).select_option(orders["id"])
            panel.get_by_label("Right input for Join").select_option(customers["id"])
            hold("modes", targets["modes"], 1300, "Pick a task, then describe the flow")

        built = retried((BUILD, BUILD_EXPLICIT, BUILD_EXPLICIT), build_setup)
        require(built.get("proposal"), "Build returned no proposal.")
        kinds = sorted(n["type"] for n in built["delta"]["added"])
        print("BUILD nodes:", kinds)
        for kind in ("join", "groupByAggregate", "chartBar", "fileOutput"):
            require(kind in kinds, f"Build proposal has no {kind} node.")
        require(kinds.count("fileInput") == 2, "Build proposal does not read both CSVs.")

        scene("Review before you apply")
        review = panel.get_by_role("region", name="Proposed changes")
        hold("proposal", review.last, 2200, "A proposal: nodes, settings and checks")
        hold("flow map", targets["flow map"], 2600, "The flow map shows every step", zoom=2.0)
        for _ in range(4):
            review.evaluate("el => el.closest('[class*=overflow]').scrollBy({top: 260, behavior: 'smooth'})")
            page.wait_for_timeout(900)
        hold("usage line", targets["usage line"].last, 2600, "Each reply shows its token usage", zoom=2.4, text=True)
        hold("apply", apply, 1300, "Nothing changes until you apply")
        save()
        pause("Saved to the canvas", 1800)

        def change_setup():
            open_panel()
            rec.caption("Ask for one more step")

        def sorts_before_output(reply):
            """One Sort Rows node, by revenue descending, wired into the File Output."""
            added = reply["delta"]["added"]
            output = next(n["id"] for n in get(path)["graph_json"]["nodes"] if n["type"] == "fileOutput")
            if [n["type"] for n in added] != ["sortRows"]:
                return False
            config = added[0]["data"]["config"]
            wired = any(e["source"] == added[0]["id"] and e["target"] == output for e in reply["delta"]["connected"])
            descending = config.get("ascending") in (False, [False])
            ok = wired and descending and any("revenue" in c for c in config.get("columns") or [])
            if not ok:
                print("CHANGE DIAGNOSTIC", {"wired": wired, "descending": descending, "columns": config.get("columns")})
            return ok

        scene("Change it in a sentence")
        changed = retried((CHANGE, CHANGE_EXPLICIT, CHANGE_EXPLICIT), change_setup, sorts_before_output)
        require(changed.get("proposal"), "Change request returned no proposal.")
        require(sorts_before_output(changed), "Change request did not add one sort before the output.")
        hold(
            "proposal",
            panel.get_by_role("region", name="Proposed changes").last,
            2400,
            "Only the new Sort step is proposed",
        )

        show_cost()
        save()

        scene("Undo any change")
        # Before any manual save: the editor's first save records the engine, and the
        # reversal guard then reports the change as superseded.
        click(panel.get_by_role("tab", name="Activity"))
        entry = targets["activity entry"]
        hold("activity entry", entry, 1600, "Activity lists every applied change")
        click(entry.locator("summary"))
        page.wait_for_timeout(1000)
        click(entry.get_by_role("button", name="Preview reversal"))
        confirm = page.get_by_role("button", name="Confirm reversal")
        expect(confirm).to_be_visible()
        hold("reversal", confirm, 2400, "Preview the reversal before you confirm")
        before = snapshot()
        click(panel.get_by_role("button", name="Cancel reversal"))
        require(snapshot() == before, "A reversal preview changed the saved flow.")
        click(panel.get_by_role("tab", name="Conversation"))
        page.keyboard.press("Escape")
        expect(panel).to_have_count(0)
        # New nodes are placed beside their neighbours; tidy the canvas before running it.
        rec.caption("Tidy the canvas and save")
        click(page.get_by_role("button", name="Auto-arrange"))
        click(page.get_by_role("button", name="Save", exact=True))
        expect(page.get_by_text("Ready to run")).to_be_visible()
        page.wait_for_timeout(600)

        scene("Run and check")
        rec.caption("Run the flow")
        result = run_flow("success")
        charts = [r for r in result["node_results"] if r["type"] == "chartBar"]
        require(charts, "The run produced no chart result.")
        node = page.locator(f'.react-flow__node[data-id="{charts[0]["node_id"]}"]')
        click(node)
        hold("chart", node, 2400, "The run passes and draws the chart")
        output = next(n for n in get(path)["graph_json"]["nodes"] if n["type"] == "fileOutput")
        click(page.locator(f'.react-flow__node[data-id="{output["id"]}"]'))
        with page.expect_download() as saved:
            page.get_by_role("button", name="Download output").click()
        try:
            check_output(saved.value.path().read_text(encoding="utf-8-sig"), totals)
        except Failed:
            print("SORT DIAGNOSTIC", sort_structure(get(path)["graph_json"]))
            raise
        pause("The CSV is sorted by revenue", 1200)

        scene("Ask the guides")
        page.go_back()
        expect(assistant).to_be_visible()
        open_panel()
        click(panel.get_by_role("button", name="Guides", exact=True))
        rec.caption("Ask how Ciaren works")
        answer = turn(GUIDE, "Ask the guides")
        citation = answer.get("citation", {}).get("url", "")
        require(
            re.fullmatch(r"https://github\.com/ciaren-labs/Ciaren/blob/[0-9a-f]{40}/docs/.+\.md#L\d+(-L\d+)?", citation)
            is not None,
            "Guide answer has no pinned citation.",
        )
        link = panel.locator("a").filter(has_text=answer["citation"]["title"]).first
        expect(link).to_be_visible()
        hold("citation", link, 2600, "The answer cites the guide it used", zoom=1.8)

        page.keyboard.press("Escape")
        expect(panel).to_have_count(0)

        scene("Diagnose a failure")
        # Navigate inside the app: a reload would drop the recording overlay.
        rec.caption("A new orders export renames a column")
        click(page.get_by_role("link", name="Datasets", exact=True))
        page.locator('input[type="file"]').set_input_files(
            {"name": "orders.csv", "mimeType": "text/csv", "buffer": renamed_csv}
        )
        page.wait_for_timeout(900)
        click(page.get_by_role("button", name="Add new version"))
        expect(page.get_by_text("Uploaded", exact=True)).to_be_visible()
        require(
            next(d for d in get("/datasets") if d["id"] == orders["id"])["latest_version"] == 2,
            "The renamed export did not become a new version.",
        )
        page.wait_for_timeout(1000)
        click(page.get_by_role("link", name="Flows", exact=True))
        click(page.get_by_text("Open", exact=True))
        expect(assistant).to_be_visible()
        source = next(
            n for n in get(path)["graph_json"]["nodes"] if n["data"]["config"].get("dataset_id") == orders["id"]
        )
        if source["data"]["config"].get("dataset_version") is not None:
            # A pinned input keeps reading the old export until it is updated.
            click(page.locator(f'.react-flow__node[data-id="{source["id"]}"]'))
            click(page.get_by_role("button", name="Update to latest"))
            click(page.get_by_role("button", name="Save", exact=True))
            expect(page.get_by_text("Ready to run")).to_be_visible()
            pinned = next(n for n in get(path)["graph_json"]["nodes"] if n["id"] == source["id"])
            require(pinned["data"]["config"]["dataset_version"] == 2, "The flow does not read the new orders export.")
        rec.caption("Run it on the new export")
        run_flow("failed")
        pause("The run fails", 2000)
        page.go_back()
        expect(assistant).to_be_visible()
        open_panel()
        click(panel.get_by_role("button", name="Diagnose", exact=True))
        rec.caption("Ask why the run failed")
        diagnosis = turn("Why did the last run fail?", "Diagnose flow")
        require(diagnosis.get("message") and "proposal" not in diagnosis, "Diagnose returned no advice.")
        hold("diagnosis", targets["reply"], 2800, "Diagnose explains the failure")

        def repair_setup():
            open_panel()
            click(panel.get_by_role("button", name="Build", exact=True))
            rec.caption("Describe the fix in one sentence")

        def scoped(reply):
            """Only the status filter changed. Otherwise print the structure, never values."""
            changed_nodes = reply["delta"]["changed"]
            if not reply["delta"]["added"] and len(changed_nodes) == 1 and repairs_status(changed_nodes[0]):
                return True
            before = {n["id"]: n["data"]["config"] for n in get(path)["graph_json"]["nodes"]}
            changed = [
                (n["type"], sorted(k for k, v in n["data"]["config"].items() if before.get(n["id"], {}).get(k) != v))
                for n in changed_nodes
            ]
            print("REPAIR DIAGNOSTIC", {"added": [n["type"] for n in reply["delta"]["added"]], "changed": changed})
            return False

        scene("Repair")
        repair = retried((REPAIR, REPAIR_EXPLICIT, REPAIR_EXPLICIT), repair_setup, scoped)
        require(repair.get("proposal"), "Repair returned no proposal.")
        require(scoped(repair), "Repair changed the wrong scope.")
        hold("proposal", panel.get_by_role("region", name="Proposed changes").last, 2200, "Only the filter changes")
        show_cost()
        save()
        rec.caption("Run again")
        result = run_flow("success")
        chart = next(r for r in result["node_results"] if r["type"] == "chartBar")
        node = page.locator(f'.react-flow__node[data-id="{chart["node_id"]}"]')
        click(node)
        hold("chart", node, 2600, "The run passes again")

    if not cost_shown:
        print("COST TOTAL not shown: every conversation had one reply.")
    entries = get(activity)["entries"]
    require(len(entries) == 3, "Activity does not list the build, the change and the repair.")
    print("PASS showcase: build, review, change, run, failed run, diagnosis, repair, cited guide, reversal preview")
    return rec.marks
