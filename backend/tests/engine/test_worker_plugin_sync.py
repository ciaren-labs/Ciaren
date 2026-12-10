"""Process-pool workers must pick up plugin-state changes (permission
revocations, disables) without a pool recycle.

Workers bootstrap plugins once at spawn; before the fix a revoked grant stayed
baked into their bridged plugin nodes for the worker's whole life — a
permission bypass. The parent now bumps a generation on every plugin reload
and passes it per task; a stale worker re-reads the persisted state before
executing.
"""

from pathlib import Path

import pandas as pd
import pytest

from app.engine import process_pool
from app.engine.executor import dataset_ref_key
from app.engine.process_pool import _sync_worker_plugins, run_graph_in_process
from app.plugins import plugin_state_generation, reload_plugins, reset_registry


def test_generation_bumps_on_reload_and_reset() -> None:
    g0 = plugin_state_generation()
    reload_plugins()
    g1 = plugin_state_generation()
    assert g1 > g0
    reset_registry()
    assert plugin_state_generation() > g1


def _record_reloads(monkeypatch) -> list[str]:
    calls: list[str] = []
    monkeypatch.setattr("app.plugins.reset_registry", lambda: calls.append("reset"))
    monkeypatch.setattr("app.plugins.get_registry", lambda: calls.append("load"))
    return calls


def test_sync_reloads_only_when_generation_moved(monkeypatch) -> None:
    calls = _record_reloads(monkeypatch)
    monkeypatch.setattr(process_pool, "_worker_plugin_generation", 5)

    _sync_worker_plugins(5)  # up to date — no reload
    assert calls == []

    _sync_worker_plugins(None)  # direct/sync callers opt out — no reload
    assert calls == []

    _sync_worker_plugins(6)  # the parent reloaded — re-sync
    assert calls == ["reset", "load"]
    assert process_pool._worker_plugin_generation == 6

    calls.clear()
    _sync_worker_plugins(6)  # already synced — idempotent
    assert calls == []


def test_failed_sync_is_retried_on_the_next_task(monkeypatch, tmp_path) -> None:
    """A rebuild failure (get_registry raising — ensure_plugins_loaded would
    swallow it) must not be recorded as a successful sync."""

    def _boom() -> None:
        raise RuntimeError("plugin dir unreadable")

    monkeypatch.setattr("app.plugins.reset_registry", lambda: None)
    monkeypatch.setattr("app.plugins.get_registry", _boom)
    monkeypatch.setattr(process_pool, "_worker_plugin_generation", 5)

    # A failed permission refresh must stop the submitted task, not execute with
    # old grants or silently omit required plugins.
    with pytest.raises(RuntimeError, match="plugin dir unreadable"):
        run_graph_in_process({}, {}, tmp_path, "pandas", plugin_generation=6)
    assert process_pool._worker_plugin_generation == 5

    calls = _record_reloads(monkeypatch)
    _sync_worker_plugins(6)  # the next task retries the sync
    assert calls == ["reset", "load"]
    assert process_pool._worker_plugin_generation == 6


def test_worker_initializer_failure_defers_to_the_task(monkeypatch, tmp_path) -> None:
    """An initializer exception would break the whole process pool; the load is
    retried on the first task instead, which fails closed on its own."""

    def _boom() -> None:
        raise OSError("plugin state unreadable")

    monkeypatch.setattr("app.plugins.get_registry", _boom)
    monkeypatch.setattr("app.plugins.reset_registry", lambda: None)
    monkeypatch.setattr("app.core.config.drop_assistant_keys", lambda: None)

    process_pool._init_worker(3)
    assert process_pool._worker_plugin_generation is None
    with pytest.raises(OSError, match="plugin state unreadable"):
        run_graph_in_process({}, {}, tmp_path, "pandas", plugin_generation=3)


def test_worker_retries_initialization_after_publication_lock(tmp_path, monkeypatch):
    import json
    import subprocess
    import sys

    from app.plugins.install import install_directory
    from app.plugins.state import PluginStateStore, plugin_state_lock

    installed = tmp_path / "installed"
    hello = Path(__file__).resolve().parents[3] / "examples/plugins/hello-node-plugin"
    install_directory(hello, install_dir=installed)
    state = PluginStateStore()
    state.set_approved("community.hello", True)
    state.save()
    monkeypatch.setenv("CIAREN_PLUGINS_DIR", str(installed))
    # An independent interpreter has no inherited registry or thread locks.
    script = """
import json, sys
from pathlib import Path
from app.engine import process_pool
process_pool._init_worker(17)
print('initialized', flush=True)
sys.stdin.readline()
root = Path(sys.argv[1])
csv = root / 'input.csv'
csv.write_text('a\\n1\\n')
graph = {
    'nodes': [
        {'id':'in', 'type':'fileInput', 'data':{'config':{'dataset_id':'ds'}}},
        {'id':'greet', 'type':'hello.greeting', 'data':{'config':{}}},
        {'id':'out', 'type':'fileOutput', 'data':{'config':{}}},
    ],
    'edges': [{'id':'a','source':'in','target':'greet'}, {'id':'b','source':'greet','target':'out'}],
}
result = process_pool.run_graph_in_process(graph, {'ds:latest':csv}, root, 'pandas', plugin_generation=17)
print(json.dumps([result.error, list(result.output_paths)]), flush=True)
"""
    with plugin_state_lock():
        child = subprocess.Popen(
            [sys.executable, "-c", script, str(tmp_path)],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        try:
            # Initialization is allowed to defer while another process publishes.
            from queue import Queue
            from threading import Thread

            messages = Queue()
            reader = Thread(target=lambda: messages.put(child.stdout.readline()), daemon=True)
            reader.start()
            assert messages.get(timeout=15).strip() == "initialized"
            reader.join(timeout=1)
        except BaseException:
            child.kill()
            child.communicate(timeout=5)
            raise
    try:
        output, error = child.communicate("continue\n", timeout=15)
        assert child.returncode == 0, error
        assert json.loads(output.strip().splitlines()[-1]) == [None, ["out"]]
    finally:
        if child.poll() is None:
            child.kill()
            child.communicate(timeout=5)


def test_run_graph_in_process_syncs_before_executing(tmp_path: Path, monkeypatch) -> None:
    """The per-task entry point performs the sync with the generation it was
    handed — the wire that carries a revocation into the worker."""
    synced: list[int | None] = []
    monkeypatch.setattr(process_pool, "_sync_worker_plugins", synced.append)

    input_csv = tmp_path / "in.csv"
    pd.DataFrame({"a": [1, None]}).to_csv(input_csv, index=False)
    out_dir = tmp_path / "out"
    out_dir.mkdir()
    graph = {
        "nodes": [
            {"id": "in1", "type": "fileInput", "data": {"config": {"dataset_id": "ds1"}}},
            {"id": "out1", "type": "fileOutput", "data": {"config": {}}},
        ],
        "edges": [{"id": "e1", "source": "in1", "target": "out1"}],
    }
    paths = {dataset_ref_key("ds1", None): input_csv}

    result = run_graph_in_process(graph, paths, out_dir, "pandas", plugin_generation=42)

    assert result.error is None
    assert synced == [42]
