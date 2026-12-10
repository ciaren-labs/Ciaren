"""Unit tests for the persisted plugin state store."""

from __future__ import annotations

import json
import warnings

import pytest

from app.core.exceptions import ConflictError
from app.plugin_api import Permission
from app.plugins.state import PluginStateStore


def test_stale_writer_cannot_restore_revoked_approval(tmp_path):
    path = tmp_path / "state.json"
    initial = PluginStateStore(path)
    initial.set_approved("plugin", True)
    initial.save()
    stale = PluginStateStore(path)
    revoked = PluginStateStore(path)
    revoked.set_approved("plugin", False)
    revoked.save()
    stale.note_seen("another-plugin")
    with pytest.raises(ConflictError):
        stale.save()
    assert not PluginStateStore(path).is_approved("plugin")


def test_lock_waits_for_a_brief_concurrent_operation(tmp_path):
    import threading
    import time

    from app.plugins.state import plugin_state_lock

    path = tmp_path / "state.json"
    held, release = threading.Event(), threading.Event()

    def _hold() -> None:
        with plugin_state_lock(path):
            held.set()
            release.wait(5)
            time.sleep(0.2)

    holder = threading.Thread(target=_hold)
    holder.start()
    try:
        assert held.wait(5)
        release.set()
        # A concurrent registry load queues behind the operation instead of a 409.
        with plugin_state_lock(path):
            pass
    finally:
        release.set()
        holder.join(5)


def test_lock_contention_still_fails_closed_after_the_wait(tmp_path, monkeypatch):
    import threading

    from app.plugins import state as state_module

    monkeypatch.setattr(state_module, "_LOCK_WAIT_SECONDS", 0.1)
    path = tmp_path / "state.json"
    held, release = threading.Event(), threading.Event()

    def _hold() -> None:
        with state_module.plugin_state_lock(path):
            held.set()
            release.wait(5)

    holder = threading.Thread(target=_hold)
    holder.start()
    try:
        assert held.wait(5)
        with pytest.raises(ConflictError), state_module.plugin_state_lock(path):
            pass
    finally:
        release.set()
        holder.join(5)


async def test_lock_contention_on_the_event_loop_fails_at_once(tmp_path):
    import threading
    import time

    from app.plugins.state import plugin_state_lock

    path = tmp_path / "state.json"
    held, release = threading.Event(), threading.Event()

    def _hold() -> None:
        with plugin_state_lock(path):
            held.set()
            release.wait(10)

    holder = threading.Thread(target=_hold)
    holder.start()
    try:
        assert held.wait(5)
        started = time.monotonic()
        # API routes take the lock on the event loop; waiting there stalls every request.
        with pytest.raises(ConflictError), plugin_state_lock(path):
            pass
        assert time.monotonic() - started < 1
    finally:
        release.set()
        holder.join(10)


def test_defaults_for_unknown_plugin(tmp_path):
    store = PluginStateStore(tmp_path / "s.json")
    assert store.is_enabled("nope") is True  # enabled by default
    assert store.granted("nope") == set()
    assert store.entry("nope") is None


def test_disable_then_enable_persists(tmp_path):
    path = tmp_path / "s.json"
    store = PluginStateStore(path)
    store.set_enabled("p1", False)
    store.save()
    # A fresh store reads the persisted value.
    assert PluginStateStore(path).is_enabled("p1") is False

    store2 = PluginStateStore(path)
    store2.set_enabled("p1", True)
    store2.save()
    assert PluginStateStore(path).is_enabled("p1") is True


def test_grant_and_revoke(tmp_path):
    path = tmp_path / "s.json"
    store = PluginStateStore(path)
    store.grant("p1", [Permission.network, Permission.credentials])
    store.save()

    reread = PluginStateStore(path)
    assert reread.granted("p1") == {Permission.network, Permission.credentials}

    reread.revoke("p1", [Permission.network])
    reread.save()
    assert PluginStateStore(path).granted("p1") == {Permission.credentials}


def test_grant_is_idempotent(tmp_path):
    store = PluginStateStore(tmp_path / "s.json")
    store.grant("p1", [Permission.network])
    store.grant("p1", [Permission.network])
    entry = store.entry("p1")
    assert entry is not None
    assert entry.granted_permissions == [Permission.network]


def test_grant_coerces_raw_permission_strings(tmp_path):
    """Callers may pass raw permission strings (CLI, internal helpers). They must
    be stored as ``Permission`` members so the model round-trips and serializes
    cleanly — no Pydantic 'expected enum' warning, no type drift."""
    path = tmp_path / "s.json"
    store = PluginStateStore(path)
    store.grant("p1", ["network", "credentials"])  # raw strings, not enum members

    entry = store.entry("p1")
    assert entry is not None
    assert all(isinstance(p, Permission) for p in entry.granted_permissions)

    # Saving must not emit a serialization warning.
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        store.save()

    # …and the persisted JSON holds the plain permission values, re-read as enums.
    on_disk = json.loads(path.read_text())["plugins"]["p1"]["granted_permissions"]
    assert on_disk == ["network", "credentials"]
    assert PluginStateStore(path).granted("p1") == {Permission.network, Permission.credentials}


def test_revoke_accepts_raw_permission_strings(tmp_path):
    store = PluginStateStore(tmp_path / "s.json")
    store.grant("p1", [Permission.network, Permission.credentials])
    store.revoke("p1", ["network"])  # raw string still matches the stored enum
    assert store.granted("p1") == {Permission.credentials}


def test_missing_permissions(tmp_path):
    store = PluginStateStore(tmp_path / "s.json")
    store.grant("p1", [Permission.network])
    missing = store.missing_permissions("p1", [Permission.network, Permission.credentials])
    assert missing == [Permission.credentials]


def test_save_is_noop_when_not_dirty(tmp_path):
    path = tmp_path / "s.json"
    store = PluginStateStore(path)
    store.save()  # nothing changed
    assert not path.exists()  # never written


def test_note_seen_records_first_seen_once(tmp_path):
    store = PluginStateStore(tmp_path / "s.json")
    store.note_seen("p1")
    first = store.entry("p1").first_seen
    assert first  # an ISO timestamp was recorded
    store.note_seen("p1")  # second call must not overwrite
    assert store.entry("p1").first_seen == first


def test_corrupt_state_file_starts_fresh(tmp_path):
    path = tmp_path / "s.json"
    path.write_text("{ not valid json", encoding="utf-8")
    store = PluginStateStore(path)  # must not raise
    assert store.is_enabled("anything") is True


def test_atomic_write_leaves_no_tmp(tmp_path):
    path = tmp_path / "s.json"
    store = PluginStateStore(path)
    store.set_enabled("p1", False)
    store.save()
    assert path.exists()
    assert json.loads(path.read_text())["plugins"]["p1"]["enabled"] is False
    assert not (tmp_path / "s.json.tmp").exists()


# -- explicit-approval gate --------------------------------------------------


def test_unknown_and_new_plugin_is_not_approved(tmp_path):
    store = PluginStateStore(tmp_path / "s.json")
    assert store.is_approved("nope") is False
    store.note_seen("p1")  # discovered, but not yet approved
    assert store.is_approved("p1") is False


def test_set_approved_persists(tmp_path):
    path = tmp_path / "s.json"
    store = PluginStateStore(path)
    store.set_approved("p1", True)
    store.save()
    assert PluginStateStore(path).is_approved("p1") is True


def test_grant_implies_approval(tmp_path):
    """Granting any permission (the 'Approve' action) opts the plugin in."""
    store = PluginStateStore(tmp_path / "s.json")
    store.note_seen("p1")
    assert store.is_approved("p1") is False
    store.grant("p1", [Permission.network])
    assert store.is_approved("p1") is True


def test_legacy_state_without_approved_is_treated_as_approved(tmp_path):
    """State files written before the `approved` field predate the gate; a plugin
    recorded then was already loading, so it must stay approved across upgrade."""
    path = tmp_path / "s.json"
    path.write_text(
        json.dumps({"plugins": {"p1": {"enabled": True, "granted_permissions": [], "first_seen": "2020-01-01"}}}),
        encoding="utf-8",
    )
    store = PluginStateStore(path)
    assert store.is_approved("p1") is True


def test_forget_removes_entry(tmp_path):
    store = PluginStateStore(tmp_path / "s.json")
    store.set_enabled("p1", False)
    store.forget("p1")
    assert store.entry("p1") is None
    assert store.is_enabled("p1") is True  # back to default
