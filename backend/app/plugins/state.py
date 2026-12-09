# SPDX-License-Identifier: AGPL-3.0-only
"""Local, persisted plugin state: which plugins are enabled and which
permissions the user has granted them.

This is the *trust/UX boundary* the architecture plan describes: a discovered
drop-in/marketplace plugin stays **pending** (not loaded, so its code never runs)
until the user explicitly approves it — even one that declares **zero** permissions,
since approving is really "let this code run", not "grant these capabilities". Any
plugin can also be disabled. State is a small JSON file under the data dir so it
survives restarts and is easy to inspect or wipe.

Python plugins are not sandboxed — approving runs ordinary code with the user's
full account access, and the declared permissions are an advisory heads-up, **not**
an enforced runtime boundary. This store gates *whether a plugin's entry point is
ever imported*; it does not constrain what the code does once it runs.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import sys
import tempfile
import threading
import time
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field

from app.core.exceptions import ConflictError
from app.plugin_api import Permission

logger = logging.getLogger("app.plugins.state")

STATE_FILENAME = "plugin_state.json"
STATE_ENV_VAR = "CIAREN_PLUGIN_STATE_FILE"
_operation_lock = threading.RLock()
_held_locks = threading.local()
# A plugin operation (install, gate change, registry load) holds the lock for a
# moment; a bounded wait lets worker and CLI loads queue instead of failing with
# 409. Callers on the event loop never wait: that would stall every request.
_LOCK_WAIT_SECONDS = 5.0
_LOCK_POLL_SECONDS = 0.05
_BUSY = "Another plugin operation is in progress; retry the request."


def _on_event_loop() -> bool:
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return False
    return True


@contextmanager
def plugin_state_lock(path: Path | None = None) -> Iterator[None]:
    """Serialize publication, gating and state writes across threads/processes.

    Off the event loop, contention waits up to ``_LOCK_WAIT_SECONDS``; on it,
    contention fails at once. Either way it fails closed rather than blocking
    indefinitely. The persistent lock file must not be removed while another
    process uses it.
    """
    lock_path = (path or default_state_path()).resolve().with_suffix(".lock")
    wait = 0.0 if _on_event_loop() else _LOCK_WAIT_SECONDS
    deadline = time.monotonic() + wait
    if not _operation_lock.acquire(timeout=wait):
        raise ConflictError(_BUSY)
    held: set[Path] = getattr(_held_locks, "paths", set())
    try:
        if lock_path in held:
            yield
            return
        lock_path.parent.mkdir(parents=True, exist_ok=True)
        with lock_path.open("a+b") as lock:
            if sys.platform == "win32":
                import msvcrt

                if lock.seek(0, os.SEEK_END) == 0:
                    lock.write(b"0")
                    lock.flush()
                while True:
                    lock.seek(0)
                    try:
                        msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
                        break
                    except OSError as exc:
                        if time.monotonic() >= deadline:
                            raise ConflictError(_BUSY) from exc
                        time.sleep(_LOCK_POLL_SECONDS)
            else:
                import fcntl

                while True:
                    try:
                        fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                        break
                    except BlockingIOError as exc:
                        if time.monotonic() >= deadline:
                            raise ConflictError(_BUSY) from exc
                        time.sleep(_LOCK_POLL_SECONDS)
            _held_locks.paths = held | {lock_path}
            try:
                yield
            finally:
                _held_locks.paths = held
                if sys.platform == "win32":
                    lock.seek(0)
                    msvcrt.locking(lock.fileno(), msvcrt.LK_UNLCK, 1)
                else:
                    fcntl.flock(lock.fileno(), fcntl.LOCK_UN)
    finally:
        _operation_lock.release()


class PluginStateEntry(BaseModel):
    """Per-plugin persisted state."""

    # Re-validate on assignment so callers that mutate ``granted_permissions``
    # with raw permission strings (CLI, internal helpers) still store proper
    # ``Permission`` members — otherwise ``model_dump(mode="json")`` emits a
    # serialization warning and the in-memory value type drifts from the schema.
    model_config = ConfigDict(validate_assignment=True)

    enabled: bool = True
    #: Whether the user has explicitly opted this plugin in (approved running its
    #: code). A freshly discovered plugin is **not** approved, so its code never runs
    #: until the user acts — even if it declares no permissions. Granting permissions
    #: or enabling counts as approval. Defaults False for new entries; see
    #: :meth:`PluginStateStore._load` for the backward-compatible read of older
    #: state files (which predate this field and were effectively approved).
    approved: bool = False
    granted_permissions: list[Permission] = Field(default_factory=list)
    #: ISO-8601 timestamp the plugin was first discovered (for "new plugin" UX).
    first_seen: str = ""
    #: How the package verified when it was installed: ``trusted`` | ``untrusted`` |
    #: ``unsigned`` | ``invalid`` | "" (unknown, e.g. a hand-dropped directory).
    signature: str = ""
    #: The signing key id recorded at install ("" when unsigned/unknown) — the
    #: trust-on-first-use pin. A reinstall under a different key means a different
    #: publisher now controls this plugin id, so approval must not carry over.
    key_id: str = ""
    #: Verified key material, not a package-supplied label. Empty legacy pins
    #: require renewed approval on the next update.
    signer_fingerprint: str = ""
    #: SHA-256 of the plugin's manifest, recorded at install ("" for source/dev
    #: installs, which aren't packaged). The loader re-hashes the installed manifest
    #: at startup and refuses to import the plugin if it differs — catching a
    #: manifest hand-edited on disk after install (e.g. to strip ``license_required``
    #: or widen ``permissions``). Best-effort, not tamper-proof: this baseline lives
    #: in this same user-writable file, so a determined local user who edits the
    #: manifest can also edit this — real license enforcement is the marketplace
    #: sandbox's job, server-side. See :func:`app.plugins.package.compute_manifest_digest`.
    manifest_digest: str = ""
    #: SHA-256 over the plugin's installed *code* files (and manifest), recorded at
    #: install ("" for source/dev installs, which are deliberately editable). The
    #: loader recomputes it at startup and refuses to import the plugin on mismatch —
    #: the package signature is only verified at install time, so without this a
    #: ``.py``/``.pyc`` swapped on disk afterwards would run with the install-time
    #: trust badge intact. Same caveat as ``manifest_digest``: best-effort, the
    #: baseline lives in this user-writable file.
    #: See :func:`app.plugins.package.compute_directory_digest`.
    code_digest: str = ""


def default_state_path() -> Path:
    """Where plugin state lives: ``CIAREN_PLUGIN_STATE_FILE`` if set, else
    ``<DATA_DIR>/plugin_state.json``."""
    override = os.environ.get(STATE_ENV_VAR)
    if override:
        return Path(override).expanduser()
    from app.core.config import get_settings

    return Path(get_settings().DATA_DIR) / STATE_FILENAME


class PluginStateStore:
    """Reads/writes the plugin-state JSON file and answers gating queries.

    Mutations mark the store dirty; call :meth:`save` to persist (the loader does
    this once after discovery, and the API does it after each change).
    """

    def __init__(self, path: Path | None = None) -> None:
        self.path = path or default_state_path()
        self._entries: dict[str, PluginStateEntry] = {}
        self._dirty = False
        self._snapshot: bytes | None = None
        self._load()

    def _load(self) -> None:
        if not self.path.is_file():
            return
        try:
            self._snapshot = self.path.read_bytes()
            raw = json.loads(self._snapshot)
            for plugin_id, data in (raw.get("plugins") or {}).items():
                # Backward compat: state files written before the `approved` field
                # predate the explicit-approval gate. A plugin already recorded then
                # was loading under the old "enabled by default" rule, so treat it as
                # approved — otherwise an upgrade would silently re-gate every plugin
                # the user already trusts.
                if isinstance(data, dict) and "approved" not in data:
                    data = {**data, "approved": True}
                self._entries[plugin_id] = PluginStateEntry.model_validate(data)
        except Exception:  # noqa: BLE001 — a corrupt state file must not break startup
            logger.warning("Could not read plugin state %s; starting fresh.", self.path, exc_info=True)
            self._entries = {}

    def save(self) -> None:
        if not self._dirty:
            return
        with plugin_state_lock(self.path):
            self.assert_current()
            payload = {"plugins": {pid: e.model_dump(mode="json") for pid, e in self._entries.items()}}
            encoded = json.dumps(payload, indent=2).encode("utf-8")
            self.path.parent.mkdir(parents=True, exist_ok=True)
            # A unique sibling avoids sharing a partially written temporary file.
            with tempfile.NamedTemporaryFile(dir=self.path.parent, delete=False) as output:
                temporary = Path(output.name)
                try:
                    output.write(encoded)
                except BaseException:
                    output.close()
                    temporary.unlink()
                    raise
            try:
                temporary.replace(self.path)
            finally:
                temporary.unlink(missing_ok=True)
            self._snapshot = encoded
            self._dirty = False

    def assert_current(self) -> None:
        """Reject a stale permission snapshot instead of restoring old grants."""
        try:
            current = self.path.read_bytes()
        except FileNotFoundError:
            current = None
        if current != self._snapshot:
            raise ConflictError("Plugin state changed; refresh and retry the request.")

    # -- queries --------------------------------------------------------------

    def entry(self, plugin_id: str) -> PluginStateEntry | None:
        return self._entries.get(plugin_id)

    def is_enabled(self, plugin_id: str) -> bool:
        """Plugins are enabled by default; only an explicit disable turns one off."""
        entry = self._entries.get(plugin_id)
        return True if entry is None else entry.enabled

    def is_approved(self, plugin_id: str) -> bool:
        """Whether the user has approved running this plugin's code. A
        not-yet-discovered or freshly discovered plugin is **not** approved, so the
        loader keeps it pending until the user enables/grants it."""
        entry = self._entries.get(plugin_id)
        return bool(entry and entry.approved)

    def granted(self, plugin_id: str) -> set[Permission]:
        entry = self._entries.get(plugin_id)
        return set(entry.granted_permissions) if entry else set()

    def signature(self, plugin_id: str) -> str:
        """The install-time signature trust outcome, or "" if unknown."""
        entry = self._entries.get(plugin_id)
        return entry.signature if entry else ""

    def recorded_manifest_digest(self, plugin_id: str) -> str:
        """The manifest digest recorded at install, or "" when none was recorded
        (a source/dev install, or state written before manifest pinning). "" means
        "nothing to verify against" — the loader skips tamper detection then."""
        entry = self._entries.get(plugin_id)
        return entry.manifest_digest if entry else ""

    def recorded_code_digest(self, plugin_id: str) -> str:
        """The install-tree code digest recorded at install, or "" when none was
        recorded (a source/dev install, or state written before code pinning). ""
        means "nothing to verify against" — the loader skips the code check then."""
        entry = self._entries.get(plugin_id)
        return entry.code_digest if entry else ""

    def missing_permissions(self, plugin_id: str, required: Iterable[Permission]) -> list[Permission]:
        granted = self.granted(plugin_id)
        return [p for p in required if p not in granted]

    # -- mutations ------------------------------------------------------------

    def note_seen(self, plugin_id: str) -> None:
        """Record first discovery of a plugin (no-op if already known)."""
        if plugin_id not in self._entries:
            self._entries[plugin_id] = PluginStateEntry(first_seen=datetime.now(UTC).isoformat())
            self._dirty = True

    def set_enabled(self, plugin_id: str, enabled: bool) -> None:
        entry = self._entries.setdefault(plugin_id, PluginStateEntry(first_seen=datetime.now(UTC).isoformat()))
        if entry.enabled != enabled:
            entry.enabled = enabled
            self._dirty = True

    def set_approved(self, plugin_id: str, approved: bool = True) -> None:
        """Record the user's explicit opt-in (or withdraw it). Enabling or granting
        permissions both approve a plugin; this is the underlying flag."""
        entry = self._entries.setdefault(plugin_id, PluginStateEntry(first_seen=datetime.now(UTC).isoformat()))
        if entry.approved != approved:
            entry.approved = approved
            self._dirty = True

    def set_signature(self, plugin_id: str, outcome: str, key_id: str = "", signer_fingerprint: str = "") -> None:
        """Record how a package verified at install time (and which key signed it),
        for later display and TOFU comparison on reinstall."""
        entry = self._entries.setdefault(plugin_id, PluginStateEntry(first_seen=datetime.now(UTC).isoformat()))
        if (entry.signature, entry.key_id, entry.signer_fingerprint) != (outcome, key_id, signer_fingerprint):
            entry.signature = outcome
            entry.key_id = key_id
            entry.signer_fingerprint = signer_fingerprint
            self._dirty = True

    def set_manifest_digest(self, plugin_id: str, digest: str) -> None:
        """Pin the manifest digest recorded at install (the baseline the loader
        re-checks the installed manifest against). Cleared to "" for source/dev
        installs, which have no packaged manifest to pin."""
        entry = self._entries.setdefault(plugin_id, PluginStateEntry(first_seen=datetime.now(UTC).isoformat()))
        if entry.manifest_digest != digest:
            entry.manifest_digest = digest
            self._dirty = True

    def set_code_digest(self, plugin_id: str, digest: str) -> None:
        """Pin the install-tree code digest recorded at install (the baseline the
        loader re-checks the installed code against). Cleared to "" for source/dev
        installs, which are deliberately editable and not pinned."""
        entry = self._entries.setdefault(plugin_id, PluginStateEntry(first_seen=datetime.now(UTC).isoformat()))
        if entry.code_digest != digest:
            entry.code_digest = digest
            self._dirty = True

    def grant(self, plugin_id: str, permissions: Iterable[Permission | str]) -> None:
        entry = self._entries.setdefault(plugin_id, PluginStateEntry(first_seen=datetime.now(UTC).isoformat()))
        # Granting is an explicit approval: the user is opting the plugin in. This
        # also covers the zero-permission case, where "Approve" grants nothing but
        # still consents to the code running.
        if not entry.approved:
            entry.approved = True
            self._dirty = True
        current = list(entry.granted_permissions)
        # Coerce raw strings (CLI / API) to Permission members so the model
        # round-trips and serializes without a Pydantic "expected enum" warning.
        for perm in (Permission(p) for p in permissions):
            if perm not in current:
                current.append(perm)
                self._dirty = True
        entry.granted_permissions = current

    def revoke(self, plugin_id: str, permissions: Iterable[Permission | str]) -> None:
        entry = self._entries.get(plugin_id)
        if entry is None:
            return
        to_remove = {Permission(p) for p in permissions}
        kept = [p for p in entry.granted_permissions if p not in to_remove]
        if len(kept) != len(entry.granted_permissions):
            entry.granted_permissions = kept
            self._dirty = True

    def forget(self, plugin_id: str) -> None:
        """Drop a plugin's state entirely (used when uninstalling)."""
        if plugin_id in self._entries:
            del self._entries[plugin_id]
            self._dirty = True

    def restore_entry(self, plugin_id: str, previous: PluginStateEntry | None) -> None:
        """Restore one entry after a failed install while holding the operation lock."""
        if previous is None:
            self.forget(plugin_id)
        else:
            self._entries[plugin_id] = previous.model_copy(deep=True)
            self._dirty = True
