"""Browser-test process only. The editor, API, DB and engine are real; keyring and provider are doubles."""

import asyncio
import sys
import time
from json import dumps, loads
from pathlib import Path
from unittest.mock import patch

import uvicorn

from app.core import assistant_keys
from app.engine.executor import FlowExecutor
from app.main import app
from app.services import assistant_provider


class Keychain(dict):
    def set_password(self, service, name, value):
        self[service, name] = value

    def get_password(self, service, name):
        return self.get((service, name))

    def delete_password(self, service, name):
        del self[service, name]


class ProviderResponse:
    status = 200

    def __init__(self, url, *, json, headers, allow_redirects):
        assert url == "https://api.openai.com/v1/responses" and not allow_redirects
        assert headers["Authorization"] == "Bearer synthetic-editor-key"
        self.data = loads(json["input"][0]["content"])
        self.content = self

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        pass

    async def iter_chunked(self, size):
        if self.data["question"] == "Wait for cancellation":
            Path("waiting").touch()
            try:
                await asyncio.sleep(30)
            except asyncio.CancelledError:
                Path("cancelled").touch()
                raise
        if "passages" in self.data:
            markers = {
                "How do I set up an API key?": "**New API key**",
                "Where can I see the history of assistant changes?": "**Preview reversal**",
            }
            marker = markers.get(self.data["question"], "left** handle")
            answer = {
                "passage": next((i for i, passage in enumerate(self.data["passages"]) if marker in passage), None)
            }
        elif "lookups" in self.data:
            first, second = self.data["lookups"]
            answer = {
                "joins": [first["join"], second["join"]],
                "features": [
                    next(f["ref"] for f in lookup["features"] if f.get("name") == name)
                    for lookup, name in ((first, "distance_km"), (second, "weight_kg"))
                ],
                "target": self.data["target"]["ref"],
                "model": "linear_regression",
            }
        elif "inputs" in self.data:
            left, right = self.data["inputs"]
            assert [left["side"], right["side"]] == ["left", "right"]

            def col(side, name):
                return next(c["index"] for c in side["columns"] if c["name"] == name)

            lk, rk = col(left, "sku"), col(right, "sku")
            assert [lk, rk] in self.data["shared_keys"]
            assert all(s not in dumps(self.data) for s in ("MISSING", "CABLE", "SLEEVE", "orders.csv", "catalog.csv"))
            answer = {
                "left": {"source": left["source"], "port": left["port"], "column": lk},
                "right": {
                    "source": right["source"],
                    "port": right["port"],
                    "column": rk,
                },
                "how": "left",
                "flag": {
                    "source": right["source"],
                    "column": col(right, "catalog_status"),
                    "equals": "active",
                    "name": "ready_to_fulfill",
                },
                "sort": {"source": left["source"], "column": col(left, "order_id")},
            }
        elif "join" in self.data:
            assert set(self.data) == {"question", "join", "how", "failure"} and self.data["how"] == "inner"
            answer = (
                {}
                if self.data["question"] == "Schedule a nightly refresh. Leave the Join unchanged."
                else {"join": self.data["join"], "how": "left"}
            )
        elif self.data["mode"] == "diagnose":
            assert "column" in self.data["last_failure"].lower()
            index = next(i for i, n in enumerate(self.data["nodes"]) if n["type"] == "sortRows")
            answer = {
                "replace": index,
                "steps": [{"kind": "sortRows", "columns": [0], "ascending": True}],
            }
        else:
            answer = {
                "steps": [
                    {"kind": "limitRows", "count": 10},
                    {"kind": "removeDuplicates"},
                ]
            }
        result = {
            "status": "completed",
            "output": [
                {
                    "type": "message",
                    "content": [{"type": "output_text", "text": dumps(answer)}],
                }
            ],
        }
        yield dumps(result).encode()


DEEPSEEK = "https://api.deepseek.com/chat/completions"
OPENCODE = "https://opencode.ai/inference/openai/v1/chat/completions"


def _chat(message, finish):
    return {
        "choices": [{"message": {"role": "assistant", **message}, "finish_reason": finish}],
        # Typical DeepSeek magnitudes, so the editor's usage lines wrap as they do in a real take.
        "usage": {"prompt_tokens": 6544, "prompt_cache_hit_tokens": 4800, "completion_tokens": 225},
    }


def _showcase_ops(request):
    """Edits for the showcase prompts. Column names are shared, so ops name columns directly."""
    question, canvas = request["question"], request["canvas"]
    nodes = {n["ref"]: n["type"] for n in canvas["nodes"]}
    if "order_status" in question:
        status = next(ref for ref, kind in nodes.items() if kind == "filterRows")
        ops = [{"op": "update_config", "node": status, "set": {"column": "order_status"}}]
        if not _repairs:
            # The first repair also edits the chart, so the recording exercises the scope retry.
            _repairs.append(True)
            chart = next(ref for ref, kind in nodes.items() if kind == "chartBar")
            ops.append({"op": "update_config", "node": chart, "set": {"title": "Revenue"}})
        return ops
    if "Sort" in question and canvas["nodes"]:
        output = next(ref for ref, kind in nodes.items() if kind == "fileOutput")
        source = next(e[0] for e in canvas["edges"] if e[2] == output)
        return [
            {"op": "disconnect", "from": source, "to": output},
            {
                "op": "add_node",
                "as": "ranked",
                "type": "sortRows",
                "config": {"columns": ["revenue"], "ascending": False},
            },
            {"op": "connect", "from": source, "to": "ranked"},
            {"op": "connect", "from": "ranked", "to": output},
        ]
    steps = [
        ("completed", "filterRows", {"column": "status", "operator": "==", "value": "completed"}),
        ("in2025", "filterRows", {"column": "order_year", "operator": "==", "value": 2025}),
        (
            "monthly",
            "groupByAggregate",
            {"group_by": ["region", "order_month"], "aggregations": {"revenue": "sum"}},
        ),
        *([("ranked", "sortRows", {"columns": ["revenue"], "ascending": False})] if "sort" in question.lower() else []),
        ("chart", "chartBar", {"title": "Revenue by region", "x": "region", "y": "revenue", "aggregate": "sum"}),
        ("output", "fileOutput", {"dataset_name": "revenue_by_region_month"}),
    ]
    ops = [
        {"op": "add_node", "as": "orders", "type": "fileInput", "config": {"dataset_id": "d0"}},
        {"op": "add_node", "as": "customers", "type": "fileInput", "config": {"dataset_id": "d1"}},
        {"op": "add_node", "as": "joined", "type": "join", "config": {"on": "customer_id", "how": "inner"}},
        {"op": "connect", "from": "orders", "to": "joined", "to_port": "left"},
        {"op": "connect", "from": "customers", "to": "joined", "to_port": "right"},
    ]
    previous = "joined"
    for ref, kind, config in steps:
        ops += [
            {"op": "add_node", "as": ref, "type": kind, "config": config},
            {"op": "connect", "from": previous, "to": ref},
        ]
        previous = ref
    return ops


_repairs = []


def showcase_reply(body):
    """A scripted tool-calling turn: one edit, validate, finish. Any failed tool result abstains
    with that result, so a broken script is visible in the editor instead of looping."""
    messages = body["messages"]
    request = loads(messages[1]["content"])
    if "tools" not in body:
        if "passages" in request:
            answer = {"passage": next((i for i, p in enumerate(request["passages"]) if "Click **Export**" in p), None)}
        else:
            answer = {"check": "configuration"}
        return _chat({"content": dumps(answer)}, "stop")
    results = [loads(m["content"]) for m in messages if m["role"] == "tool"]
    if results and not results[-1].get("ok", True):
        name, args = "abstain", {"reason": "unsupported_request", "detail": dumps(results[-1])[:1000]}
    elif not results:
        name, args = "propose_edit", {"ops": _showcase_ops(request)}
    elif len(results) == 1:
        name, args = "validate", {}
    else:
        name, args = "finish", {"summary": "The proposal is ready for review.", "notes": []}
    call = {"id": f"call_{len(results)}", "type": "function", "function": {"name": name, "arguments": dumps(args)}}
    return _chat({"content": "", "tool_calls": [call]}, "tool_calls")


def guided_reply(body):
    request = loads(body["messages"][1]["content"])
    assert body["model"] == "minimax-m3" and "tools" not in body
    assert request["mode"] == "build"
    if request["nodes"]:
        assert request["question"] == "Change the existing Limit Rows step to keep one city."
        limit = next(node for node in request["nodes"] if node["type"] == "limitRows")
        answer = {"replace": limit["index"], "steps": [{"kind": "limitRows", "count": 1}]}
        return _chat({"content": dumps(answer)}, "stop")
    count = {
        "Sum units by city, sort largest first and keep two cities.": 2,
        "Sum units by city, sort largest first and keep one city.": 1,
    }[request["question"]]
    answer = {
        "steps": [
            {"kind": "groupByAggregate", "columns": [0], "aggregations": [{"column": 1, "function": "sum"}]},
            {"kind": "sortRows", "columns": [1], "ascending": False},
            {"kind": "limitRows", "count": count},
        ]
    }
    return _chat({"content": dumps(answer)}, "stop")


class ChatProviderResponse(ProviderResponse):
    def __init__(self, reply, *, json, headers, allow_redirects):
        assert not allow_redirects and headers["Authorization"] == "Bearer synthetic-editor-key"
        self.body = json
        self.content = self
        self.reply = reply

    async def iter_chunked(self, size):
        yield dumps(self.reply(self.body)).encode()


def provider_post(url, **kwargs):
    reply = {DEEPSEEK: showcase_reply, OPENCODE: guided_reply}.get(url)
    return ChatProviderResponse(reply, **kwargs) if reply else ProviderResponse(url, **kwargs)


# An E2E synchronisation point in the actual compute thread. Tests can edit the
# canvas while the real executor is in flight, then release it to process the CSVs.
execute = FlowExecutor.run_with_results


def controlled_compute(self, *args, **kwargs):
    if Path("hold-compute").is_file():
        Path("computing").touch()
        stop = time.monotonic() + 20
        while not Path("release-compute").is_file() and time.monotonic() < stop:
            time.sleep(0.03)
        if not Path("release-compute").is_file():
            raise TimeoutError("Editor did not release the test run")
    return execute(self, *args, **kwargs)


class FixtureServer(uvicorn.Server):
    async def on_tick(self, counter):
        # Let the interpreter serving the fixture exit, even behind a Windows venv launcher.
        return Path("shutdown-fixture").is_file() or await super().on_tick(counter)


if __name__ == "__main__":
    keychain = Keychain()
    with (
        patch.object(FlowExecutor, "run_with_results", controlled_compute),
        patch.object(assistant_keys, "_backend", return_value=keychain),
        patch.object(
            assistant_provider.aiohttp.ClientSession,
            "post",
            side_effect=provider_post,
        ),
    ):
        FixtureServer(uvicorn.Config(app, host="127.0.0.1", port=int(sys.argv[1]), log_level="warning")).run()
