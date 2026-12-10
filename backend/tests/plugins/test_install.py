"""Installing/uninstalling .ciarenplugin packages, with verification + zip-slip guard."""

from __future__ import annotations

import hashlib
import json
import zipfile
from pathlib import Path

import pytest

from app.plugin_api import ServiceRegistry, signing
from app.plugins import install as install_mod
from app.plugins import package
from app.plugins.install import (
    InstallError,
    _safe_target_name,
    install_ciarenplugin,
    install_directory,
    uninstall_plugin,
)
from app.plugins.loader import load_plugins
from app.plugins.package import compute_manifest_digest
from app.plugins.state import PluginStateStore

_HAS_CRYPTO = signing.signing_available()

_MANIFEST = {
    "id": "community.inst",
    "name": "Inst Plugin",
    "version": "1.0.0",
    "entrypoint": "inst_plugin:InstPlugin",
    "permissions": [],
}


@pytest.fixture
def src(tmp_path):
    d = tmp_path / "src"
    d.mkdir()
    (d / "ciaren-plugin.json").write_text(json.dumps(_MANIFEST), encoding="utf-8")
    (d / "inst_plugin.py").write_text("InstPlugin = object\n", encoding="utf-8")
    return d


def test_install_unsigned_then_uninstall(src, tmp_path):
    pkg = package.pack_directory(src, tmp_path / "p.ciarenplugin")
    install_dir = tmp_path / "installed"
    res = install_ciarenplugin(pkg, install_dir=install_dir)
    assert res.plugin_id == "community.inst"
    assert (res.location / "ciaren-plugin.json").is_file()
    assert (res.location / "inst_plugin.py").is_file()

    assert uninstall_plugin("community.inst", install_dir=install_dir) is True
    assert not res.location.exists()
    # Idempotent: uninstalling again reports nothing removed.
    assert uninstall_plugin("community.inst", install_dir=install_dir) is False


def test_uninstall_state_failure_is_reported_without_removing_files(src, tmp_path, monkeypatch):
    installed = install_directory(src, install_dir=tmp_path / "installed")

    def unavailable_state(self):
        raise OSError("synthetic state-write failure")

    monkeypatch.setattr(PluginStateStore, "save", unavailable_state)
    with pytest.raises(OSError, match="state-write failure"):
        uninstall_plugin("community.inst", install_dir=installed.location.parent)
    assert (installed.location / "inst_plugin.py").is_file()


def test_install_refuses_existing_without_force(src, tmp_path):
    pkg = package.pack_directory(src, tmp_path / "p.ciarenplugin")
    install_dir = tmp_path / "installed"
    install_ciarenplugin(pkg, install_dir=install_dir)
    with pytest.raises(InstallError):
        install_ciarenplugin(pkg, install_dir=install_dir)
    # force overwrites.
    install_ciarenplugin(pkg, install_dir=install_dir, force=True)


def test_install_from_directory(src, tmp_path):
    install_dir = tmp_path / "installed"
    res = install_directory(src, install_dir=install_dir)
    assert (res.location / "inst_plugin.py").is_file()


@pytest.mark.parametrize("plugin_id", ["community.inst.", "CON", "nul.txt", "com1", "LPT9.plugin", "communitı.inst"])
def test_install_refuses_nonportable_directory_id(src, tmp_path, plugin_id):
    manifest = {**_MANIFEST, "id": plugin_id}
    (src / "ciaren-plugin.json").write_text(json.dumps(manifest), encoding="utf-8")
    with pytest.raises(InstallError, match="invalid plugin id"):
        install_directory(src, install_dir=tmp_path / "installed")


def test_legacy_unicode_alias_cannot_be_replaced(src, tmp_path):
    base = tmp_path / "installed"
    legacy = base / "communıty.inst"
    legacy.mkdir(parents=True)
    (legacy / "inst_plugin.py").write_text("original = True\n", encoding="utf-8")
    with pytest.raises(InstallError, match="case"):
        install_directory(src, install_dir=base, force=True)
    assert (legacy / "inst_plugin.py").read_text(encoding="utf-8") == "original = True\n"


def test_install_rejects_resolved_parent_alias(src, tmp_path, monkeypatch):
    (src / "LongDirectory").mkdir()
    (src / "LongDirectory" / "first.txt").write_text("first", encoding="utf-8")
    # The patched resolve below maps this directory onto LongDirectory, as an 8.3
    # short name would. A literal "LONGDI~1" cannot be created here: on Windows
    # volumes with 8.3 names it already exists as LongDirectory's real alias.
    (src / "AliasDirectory").mkdir()
    (src / "AliasDirectory" / "second.txt").write_text("second", encoding="utf-8")
    archive = package.pack_directory(src, tmp_path / "alias.ciarenplugin")
    original_resolve = Path.resolve

    def resolve_alias(path, *args, **kwargs):
        resolved = original_resolve(path, *args, **kwargs)
        if resolved.parent.name == "AliasDirectory" and "payload" in resolved.parts:
            return resolved.parent.with_name("LongDirectory") / resolved.name
        return resolved

    monkeypatch.setattr(Path, "resolve", resolve_alias)
    with pytest.raises(InstallError, match="alias"):
        install_ciarenplugin(archive, install_dir=tmp_path / "installed")


def test_signed_alias_cannot_change_installed_bytes_by_member_order(tmp_path):
    entries = {
        "ciaren-plugin.json": json.dumps(_MANIFEST).encode(),
        "inst_plugin.py": b"VALUE = 'canonical'\n",
        "./inst_plugin.py": b"VALUE = 'alias'\n",
    }
    digest = hashlib.sha256()
    for name, content in sorted(entries.items()):
        digest.update(name.encode())
        digest.update(len(content).to_bytes(8, "big"))
        digest.update(content)
    private, public = signing.generate_keypair()
    signature = package.PackageSignature(key_id="fixture-key", digest=digest.hexdigest(), signature="")
    signature.signature = signing.sign(private, signature.signed_message())
    outcomes = []
    for index, members in enumerate((list(entries.items()), list(reversed(entries.items())))):
        archive = tmp_path / f"order-{index}.ciarenplugin"
        with zipfile.ZipFile(archive, "w") as zf:
            for name, content in members:
                zf.writestr(name, content)
            zf.writestr("ciaren-signature.json", signature.model_dump_json())
        try:
            installed = install_ciarenplugin(
                archive,
                install_dir=tmp_path / f"installed-{index}",
                trusted_keys={"fixture-key": public},
                require_trusted=True,
            )
        except InstallError:
            outcomes.append("rejected")
        else:
            outcomes.append(
                (
                    installed.verification.outcome,
                    installed.verification.digest,
                    (installed.location / "inst_plugin.py").read_text(),
                )
            )
    assert outcomes == ["rejected", "rejected"]


def test_require_trusted_refuses_unsigned(src, tmp_path):
    pkg = package.pack_directory(src, tmp_path / "p.ciarenplugin")
    with pytest.raises(InstallError, match="trusted"):
        install_ciarenplugin(pkg, install_dir=tmp_path / "i", require_trusted=True)


def test_install_rejects_zip_slip(tmp_path):
    # Craft a malicious package with a path-traversal entry.
    pkg = tmp_path / "evil.ciarenplugin"
    with zipfile.ZipFile(pkg, "w") as zf:
        zf.writestr("ciaren-plugin.json", json.dumps(_MANIFEST))
        zf.writestr("../escape.py", "pwned = True\n")
    with pytest.raises(InstallError, match="unsafe path"):
        install_ciarenplugin(pkg, install_dir=tmp_path / "i")
    # Nothing escaped the install root.
    assert not (tmp_path / "escape.py").exists()


def test_install_rejects_absolute_path_entry(tmp_path):
    # An absolute path in the archive is a distinct traversal vector from "../".
    pkg = tmp_path / "evil.ciarenplugin"
    with zipfile.ZipFile(pkg, "w") as zf:
        zf.writestr("ciaren-plugin.json", json.dumps(_MANIFEST))
        zf.writestr("/etc/cron.d/pwn", "pwned\n")
    with pytest.raises(InstallError, match="unsafe path"):
        install_ciarenplugin(pkg, install_dir=tmp_path / "i")


def test_install_rejects_backslash_path_entry(tmp_path):
    # A backslash separator is a Windows traversal vector; reject it lexically.
    pkg = tmp_path / "evil.ciarenplugin"
    with zipfile.ZipFile(pkg, "w") as zf:
        zf.writestr("ciaren-plugin.json", json.dumps(_MANIFEST))
        zf.writestr("..\\escape.py", "pwned = True\n")
    with pytest.raises(InstallError, match="unsafe path"):
        install_ciarenplugin(pkg, install_dir=tmp_path / "i")


def test_install_rejects_symlink_entry(tmp_path):
    # A symlink entry could redirect later reads/writes outside the tree.
    pkg = tmp_path / "evil.ciarenplugin"
    with zipfile.ZipFile(pkg, "w") as zf:
        zf.writestr("ciaren-plugin.json", json.dumps(_MANIFEST))
        info = zipfile.ZipInfo("link.py")
        info.external_attr = (0o120777 | 0o100000) << 16  # S_IFLNK mode bits
        zf.writestr(info, "/etc/passwd")
    with pytest.raises(InstallError, match="symlink"):
        install_ciarenplugin(pkg, install_dir=tmp_path / "i")


def test_install_rejects_too_many_entries(src, tmp_path, monkeypatch):
    monkeypatch.setattr(package, "MAX_ENTRIES", 1)
    pkg = package.pack_directory(src, tmp_path / "p.ciarenplugin")  # manifest + module = 2 entries
    with pytest.raises(InstallError, match="too many entries"):
        install_ciarenplugin(pkg, install_dir=tmp_path / "i")


def test_install_rejects_oversized_entry(src, tmp_path, monkeypatch):
    monkeypatch.setattr(package, "MAX_ENTRY_BYTES", 4)
    pkg = package.pack_directory(src, tmp_path / "p.ciarenplugin")
    with pytest.raises(InstallError, match="too large"):
        install_ciarenplugin(pkg, install_dir=tmp_path / "i")


def test_safe_target_name_rejects_invalid_ids():
    # Injective: a separator must not be silently rewritten to "_" (which would
    # let two ids collide on one install dir).
    for bad in ("a/b", "a:b", "..", "", "a b"):
        with pytest.raises(InstallError):
            _safe_target_name(bad)
    assert _safe_target_name("community.hello") == "community.hello"


@pytest.mark.skipif(not _HAS_CRYPTO, reason="cryptography not installed")
def test_install_trusted_signed_package(src, tmp_path):
    pkg = package.pack_directory(src, tmp_path / "p.ciarenplugin")
    priv, pub = signing.generate_keypair()
    package.sign_package(pkg, priv, key_id="kid-1", publisher="acme")
    res = install_ciarenplugin(
        pkg,
        install_dir=tmp_path / "i",
        require_trusted=True,
        trusted_keys={"kid-1": pub},
    )
    assert res.verification.outcome == "trusted"


@pytest.mark.skipif(not _HAS_CRYPTO, reason="cryptography not installed")
def test_install_refuses_tampered_package(src, tmp_path):
    pkg = package.pack_directory(src, tmp_path / "p.ciarenplugin")
    priv, _ = signing.generate_keypair()
    package.sign_package(pkg, priv, key_id="kid-1")
    with zipfile.ZipFile(pkg) as zf:
        entries = {n: zf.read(n) for n in zf.namelist()}
    entries["inst_plugin.py"] = b"# tampered\n"
    with zipfile.ZipFile(pkg, "w") as zf:
        for n, d in entries.items():
            zf.writestr(n, d)
    with pytest.raises(InstallError):
        install_ciarenplugin(pkg, install_dir=tmp_path / "i")


# -- TOFU signer pinning -------------------------------------------------------


def _state():
    from app.plugins.state import PluginStateStore

    return PluginStateStore()


def _approve(plugin_id):
    s = _state()
    s.set_approved(plugin_id, True)
    s.save()


@pytest.mark.skipif(not _HAS_CRYPTO, reason="cryptography not installed")
def test_reinstall_same_key_keeps_approval(src, tmp_path):
    pkg = package.pack_directory(src, tmp_path / "p.ciarenplugin")
    priv, pub = signing.generate_keypair()
    package.sign_package(pkg, priv, key_id="kid-1")
    install_ciarenplugin(pkg, install_dir=tmp_path / "i", trusted_keys={"kid-1": pub})
    _approve("community.inst")

    install_ciarenplugin(pkg, install_dir=tmp_path / "i", trusted_keys={"kid-1": pub}, force=True)
    s = _state()
    assert s.is_approved("community.inst") is True
    assert s.entry("community.inst").key_id == "kid-1"
    assert s.signature("community.inst") == "trusted"


@pytest.mark.parametrize("previous_trusted,next_trusted", [(False, False), (True, False), (False, True), (True, True)])
def test_unverified_signer_continuity_withdraws_approval(src, tmp_path, previous_trusted, next_trusted):
    """A package-supplied key label cannot prove continuity of approved code."""
    pkg = package.pack_directory(src, tmp_path / "first.ciarenplugin")
    first_private, first_public = signing.generate_keypair()
    package.sign_package(pkg, first_private, key_id="publisher")
    install_dir = tmp_path / "installed"
    install_ciarenplugin(
        pkg, install_dir=install_dir, trusted_keys={"publisher": first_public} if previous_trusted else {}
    )
    _approve("community.inst")

    (src / "inst_plugin.py").write_text("raise RuntimeError('replacement imported')\n", encoding="utf-8")
    replacement = package.pack_directory(src, tmp_path / "replacement.ciarenplugin")
    other_private, other_public = signing.generate_keypair()
    package.sign_package(replacement, other_private, key_id="publisher")
    install_ciarenplugin(
        replacement,
        install_dir=install_dir,
        trusted_keys={"publisher": other_public} if next_trusted else {},
        force=True,
    )

    result = load_plugins(ServiceRegistry(), include_entry_points=False, plugin_dirs=[install_dir], state=_state())
    assert result.errors == []
    assert result.loaded == []
    assert [item.plugin_id for item in result.gated] == ["community.inst"]
    assert not _state().is_approved("community.inst")


def test_failed_package_update_preserves_source_install(src, tmp_path):
    """A rejected replacement must never inherit approval of an editable install."""
    install_dir = tmp_path / "installed"
    original = install_directory(src, install_dir=install_dir)
    _approve("community.inst")
    previous_code = (original.location / "inst_plugin.py").read_bytes()
    previous_state = _state().path.read_bytes()
    pkg = tmp_path / "invalid.ciarenplugin"
    with zipfile.ZipFile(pkg, "w") as archive:
        archive.writestr("ciaren-plugin.json", json.dumps(_MANIFEST))
        archive.writestr("inst_plugin.py", "raise RuntimeError('unapproved replacement')\n")
        archive.writestr("../outside.txt", "rejected entry")
    with pytest.raises((InstallError, package.PackageError)):
        install_ciarenplugin(pkg, install_dir=install_dir, force=True)
    assert (original.location / "inst_plugin.py").read_bytes() == previous_code
    assert _state().path.read_bytes() == previous_state


@pytest.mark.parametrize("from_directory", [False, True])
def test_failed_state_commit_restores_previous_install(src, tmp_path, monkeypatch, from_directory):
    install_dir = tmp_path / "installed"
    original = install_directory(src, install_dir=install_dir)
    _approve("community.inst")
    previous_code = (original.location / "inst_plugin.py").read_bytes()
    previous_state = _state().path.read_bytes()
    (src / "inst_plugin.py").write_text("replacement = True\n", encoding="utf-8")
    pkg = package.pack_directory(src, tmp_path / "replacement.ciarenplugin")

    def unavailable_state(self):
        raise OSError("synthetic state-write failure")

    monkeypatch.setattr(PluginStateStore, "save", unavailable_state)
    with pytest.raises(OSError, match="state-write failure"):
        if from_directory:
            install_directory(src, install_dir=install_dir, force=True)
        else:
            install_ciarenplugin(pkg, install_dir=install_dir, force=True)
    assert (original.location / "inst_plugin.py").read_bytes() == previous_code
    assert _state().path.read_bytes() == previous_state


def test_replacement_not_visible_before_approval_is_recorded(src, tmp_path, monkeypatch):
    original = install_directory(src, install_dir=tmp_path / "installed")
    _approve("community.inst")
    old_code = (original.location / "inst_plugin.py").read_bytes()
    (src / "inst_plugin.py").write_text("replacement = True\n", encoding="utf-8")
    save = PluginStateStore.save

    def observe_save(self):
        assert (original.location / "inst_plugin.py").read_bytes() == old_code
        save(self)

    monkeypatch.setattr(PluginStateStore, "save", observe_save)
    install_directory(src, install_dir=original.location.parent, force=True)
    assert not _state().is_approved("community.inst")


@pytest.mark.parametrize("failure", ["backup", "publish", "restore"])
def test_failed_publication_preserves_recoverable_prior_install(src, tmp_path, monkeypatch, failure):
    original = install_directory(src, install_dir=tmp_path / "installed")
    _approve("community.inst")
    previous_state = _state().path.read_bytes()
    previous_code = (original.location / "inst_plugin.py").read_bytes()
    (src / "inst_plugin.py").write_text("replacement = True\n", encoding="utf-8")
    rename = Path.rename

    def fail_rename(path, destination):
        if (
            failure == "backup"
            and path == original.location
            or failure in ("publish", "restore")
            and path.name == "payload"
            or failure == "restore"
            and path.name == "previous"
        ):
            raise OSError("synthetic publication failure")
        return rename(path, destination)

    monkeypatch.setattr(Path, "rename", fail_rename)
    with pytest.raises((OSError, InstallError)):
        install_directory(src, install_dir=original.location.parent, force=True)
    if failure == "restore":
        backups = list(original.location.parent.glob(".ciaren-install-*/previous/inst_plugin.py"))
        assert len(backups) == 1
        assert backups[0].read_bytes() == previous_code
    else:
        assert (original.location / "inst_plugin.py").read_bytes() == previous_code
        assert _state().path.read_bytes() == previous_state


@pytest.mark.parametrize("contender_id", ["community.inst", "COMMUNITY.INST"])
def test_staged_install_rechecks_winner_under_publication_lock(src, tmp_path, monkeypatch, contender_id):
    contender = tmp_path / "contender"
    contender.mkdir()
    (contender / "ciaren-plugin.json").write_text(json.dumps({**_MANIFEST, "id": contender_id}), encoding="utf-8")
    (contender / "inst_plugin.py").write_text("winner = True\n", encoding="utf-8")
    base = tmp_path / "installed"
    copytree = install_mod.shutil.copytree

    def stage_and_publish_contender(source, destination, **kwargs):
        result = copytree(source, destination, **kwargs)
        if source == src:
            install_directory(contender, install_dir=base)
        return result

    monkeypatch.setattr(install_mod.shutil, "copytree", stage_and_publish_contender)
    with pytest.raises(InstallError):
        install_directory(src, install_dir=base)
    assert (base / contender_id / "inst_plugin.py").read_text(encoding="utf-8") == "winner = True\n"


def test_loader_cannot_interleave_with_install_publication(src, tmp_path, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from threading import current_thread

    from app.core.exceptions import ConflictError
    from app.plugins import state as state_module

    # A worker-thread loader waits _LOCK_WAIT_SECONDS for the lock before failing
    # closed; shorten that wait so its ConflictError arrives within the timeout.
    monkeypatch.setattr(state_module, "_LOCK_WAIT_SECONDS", 0.1)
    original = install_directory(src, install_dir=tmp_path / "installed")
    _approve("community.inst")
    save = PluginStateStore.save
    owner = current_thread()

    def load_concurrently():
        return load_plugins(
            ServiceRegistry(),
            plugin_dirs=[original.location.parent],
            include_entry_points=False,
            state=PluginStateStore(),
        )

    def concurrent_save(self):
        if current_thread() is not owner:
            return save(self)
        with ThreadPoolExecutor(max_workers=1) as executor:
            pending = executor.submit(load_concurrently)
            with pytest.raises(ConflictError):
                pending.result(timeout=2)
        save(self)

    monkeypatch.setattr(PluginStateStore, "save", concurrent_save)
    install_directory(src, install_dir=original.location.parent, force=True)


def test_other_process_cannot_write_state_during_publication(src, tmp_path, monkeypatch):
    import subprocess
    import sys

    install_directory(src, install_dir=tmp_path / "installed")
    save = PluginStateStore.save
    child = """
from app.core.exceptions import ConflictError
from app.plugins.state import PluginStateStore
state = PluginStateStore()
state.note_seen('concurrent-writer')
try:
    state.save()
except ConflictError:
    raise SystemExit(0)
raise SystemExit(1)
"""

    def concurrent_save(self):
        # A cold child imports the plugin runtime before attempting the lock.
        result = subprocess.run([sys.executable, "-c", child], capture_output=True, timeout=45)
        assert result.returncode == 0, result.stderr.decode()
        save(self)

    monkeypatch.setattr(PluginStateStore, "save", concurrent_save)
    install_directory(src, install_dir=tmp_path / "installed", force=True)


def test_uninstall_rejects_differently_cased_id(src, tmp_path):
    installed = install_directory(src, install_dir=tmp_path / "installed")
    with pytest.raises(InstallError, match="case"):
        uninstall_plugin("COMMUNITY.INST", install_dir=installed.location.parent)
    assert (installed.location / "inst_plugin.py").is_file()


def test_install_uses_verified_snapshot_when_source_changes(src, tmp_path, monkeypatch):
    pkg = package.pack_directory(src, tmp_path / "original.ciarenplugin")
    verified_code = (src / "inst_plugin.py").read_bytes()
    (src / "inst_plugin.py").write_text("replacement = True\n", encoding="utf-8")
    replacement = package.pack_directory(src, tmp_path / "replacement.ciarenplugin").read_bytes()
    verify = install_mod.verify_package

    def change_source_after_verification(path, trusted_keys):
        result = verify(path, trusted_keys)
        pkg.write_bytes(replacement)
        return result

    monkeypatch.setattr(install_mod, "verify_package", change_source_after_verification)
    result = install_ciarenplugin(pkg, install_dir=tmp_path / "installed")
    assert (result.location / "inst_plugin.py").read_bytes() == verified_code


@pytest.mark.parametrize("alias", ["./inst_plugin.py", "INST_PLUGIN.PY", "inst_plugin.py.", "inst_plugin.py "])
def test_install_rejects_ambiguous_archive_paths(src, tmp_path, alias):
    """Signed names must map to unique portable destinations, independent of ZIP order."""
    pkg = package.pack_directory(src, tmp_path / "aliases.ciarenplugin")
    with zipfile.ZipFile(pkg, "a") as archive:
        archive.writestr(alias, "different contents\n")
    with pytest.raises((InstallError, package.PackageError)):
        install_ciarenplugin(pkg, install_dir=tmp_path / "installed")


@pytest.mark.skipif(not _HAS_CRYPTO, reason="cryptography not installed")
def test_reinstall_under_different_key_withdraws_approval(src, tmp_path):
    """A plugin id is claimable: approval given to key A's code must not carry
    over to a replacement signed by key B."""
    pkg = package.pack_directory(src, tmp_path / "p.ciarenplugin")
    priv_a, pub_a = signing.generate_keypair()
    package.sign_package(pkg, priv_a, key_id="key-a")
    install_ciarenplugin(pkg, install_dir=tmp_path / "i", trusted_keys={"key-a": pub_a})
    _approve("community.inst")

    priv_b, pub_b = signing.generate_keypair()
    package.sign_package(pkg, priv_b, key_id="key-b")
    install_ciarenplugin(pkg, install_dir=tmp_path / "i", trusted_keys={"key-b": pub_b}, force=True)
    s = _state()
    assert s.is_approved("community.inst") is False
    assert s.entry("community.inst").key_id == "key-b"


@pytest.mark.skipif(not _HAS_CRYPTO, reason="cryptography not installed")
def test_trust_downgrade_withdraws_approval(src, tmp_path):
    """trusted -> unsigned on reinstall is a publisher-identity break, not an update."""
    pkg = package.pack_directory(src, tmp_path / "p.ciarenplugin")
    priv, pub = signing.generate_keypair()
    package.sign_package(pkg, priv, key_id="kid-1")
    install_ciarenplugin(pkg, install_dir=tmp_path / "i", trusted_keys={"kid-1": pub})
    _approve("community.inst")

    unsigned = package.pack_directory(src, tmp_path / "p2.ciarenplugin")
    install_ciarenplugin(unsigned, install_dir=tmp_path / "i", trusted_keys={"kid-1": pub}, force=True)
    s = _state()
    assert s.is_approved("community.inst") is False
    assert s.signature("community.inst") == "unsigned"


def test_reinstall_unsigned_over_unsigned_withdraws_approval(src, tmp_path):
    """A plugin id is claimable and an unsigned package carries no signer identity,
    so approval given to one unsigned package must not carry over to a different
    unsigned package that claims the same id — the new code re-gates to pending."""
    pkg = package.pack_directory(src, tmp_path / "p1.ciarenplugin")
    install_ciarenplugin(pkg, install_dir=tmp_path / "i")
    _approve("community.inst")

    pkg2 = package.pack_directory(src, tmp_path / "p2.ciarenplugin")
    install_ciarenplugin(pkg2, install_dir=tmp_path / "i", force=True)
    s = _state()
    assert s.is_approved("community.inst") is False
    assert s.signature("community.inst") == "unsigned"


def test_install_records_signature_state(src, tmp_path):
    """Installs (package or directory) persist the verification outcome so the UI
    trust badge works without the original archive."""
    pkg = package.pack_directory(src, tmp_path / "p.ciarenplugin")
    install_ciarenplugin(pkg, install_dir=tmp_path / "i")
    assert _state().signature("community.inst") == "unsigned"


# -- post-install tamper detection (re-verify on startup) ----------------------


def test_installed_manifest_digest_recorded(src, tmp_path):
    """A packaged install pins the manifest digest; it reproduces exactly when the
    installed manifest is re-hashed (no false positive on a pristine install)."""
    pkg = package.pack_directory(src, tmp_path / "p.ciarenplugin")
    res = install_ciarenplugin(pkg, install_dir=tmp_path / "i")
    recorded = _state().recorded_manifest_digest("community.inst")
    assert recorded  # a packaged install always pins one
    assert compute_manifest_digest(res.location / "ciaren-plugin.json") == recorded


def test_load_refuses_tampered_manifest(src, tmp_path):
    """Editing the installed manifest on disk (the license/permission-gate bypass)
    changes its digest, so the loader refuses to import the plugin — its code never
    runs, and the edit never reaches the gates that read the manifest."""
    pkg = package.pack_directory(src, tmp_path / "p.ciarenplugin")
    install_dir = tmp_path / "i"
    res = install_ciarenplugin(pkg, install_dir=install_dir)
    s = _state()
    s.set_enabled("community.inst", True)
    s.set_approved("community.inst", True)
    s.save()
    # Hand-edit the installed manifest (kept valid so it parses — the point is the
    # bytes changed since the pinned install).
    manifest_path = res.location / "ciaren-plugin.json"
    data = json.loads(manifest_path.read_text(encoding="utf-8"))
    data["name"] = "Tampered"
    manifest_path.write_text(json.dumps(data), encoding="utf-8")

    reg = ServiceRegistry()
    result = load_plugins(reg, include_entry_points=False, plugin_dirs=[install_dir], state=PluginStateStore())
    assert result.loaded == []
    assert result.gated == []  # tamper is refused outright, not merely gated
    assert len(result.errors) == 1
    assert "community.inst" in result.errors[0].error
    assert "manifest" in result.errors[0].error


def test_load_allows_untampered_managed_install(src, tmp_path):
    """The sibling of the tamper test: an untouched managed install passes the
    manifest check (it then gates on approval like any drop-in, not an error)."""
    pkg = package.pack_directory(src, tmp_path / "p.ciarenplugin")
    install_dir = tmp_path / "i"
    install_ciarenplugin(pkg, install_dir=install_dir)
    reg = ServiceRegistry()
    result = load_plugins(reg, include_entry_points=False, plugin_dirs=[install_dir], state=PluginStateStore())
    assert result.errors == []  # no digest error
    assert [g.plugin_id for g in result.gated] == ["community.inst"]


def test_load_ignores_runtime_files_written_into_install_dir(src, tmp_path):
    """The code digest covers code files only, so a plugin that writes a cache/data
    file into its own install directory at runtime is NOT mistaken for tampered (an
    availability regression an everything-digest would have caused). A code edit,
    by contrast, IS refused — see tests/plugins/test_code_tamper.py."""
    pkg = package.pack_directory(src, tmp_path / "p.ciarenplugin")
    install_dir = tmp_path / "i"
    res = install_ciarenplugin(pkg, install_dir=install_dir)
    s = _state()
    s.set_enabled("community.inst", True)
    s.set_approved("community.inst", True)
    s.save()
    # Simulate a runtime write (a downloaded model, a cache DB, a log) — not a code
    # file, so it must not trip either tamper check.
    (res.location / "runtime_cache.dat").write_bytes(b"downloaded-at-runtime")
    reg = ServiceRegistry()
    result = load_plugins(reg, include_entry_points=False, plugin_dirs=[install_dir], state=PluginStateStore())
    assert all("changed on disk" not in e.error for e in result.errors)


def test_load_skips_tamper_check_for_source_install(src, tmp_path):
    """A source-directory install pins no manifest digest, so a later edit is not
    flagged — the check only guards packaged installs, keeping dev workflow intact."""
    install_dir = tmp_path / "i"
    res = install_directory(src, install_dir=install_dir)
    assert _state().recorded_manifest_digest("community.inst") == ""
    data = json.loads((res.location / "ciaren-plugin.json").read_text(encoding="utf-8"))
    data["name"] = "Edited In Dev"
    (res.location / "ciaren-plugin.json").write_text(json.dumps(data), encoding="utf-8")
    reg = ServiceRegistry()
    result = load_plugins(reg, include_entry_points=False, plugin_dirs=[install_dir], state=PluginStateStore())
    assert all("manifest changed" not in e.error for e in result.errors)


# -- install-time compatibility preflight -------------------------------------


def _src_with(tmp_path, name, **manifest_overrides):
    d = tmp_path / name
    d.mkdir()
    (d / "ciaren-plugin.json").write_text(json.dumps({**_MANIFEST, **manifest_overrides}), encoding="utf-8")
    (d / "inst_plugin.py").write_text("InstPlugin = object\n", encoding="utf-8")
    return d


def test_install_rejects_incompatible_api_version(tmp_path):
    """A plugin built against a contract the backend does not provide is refused at
    install (the loader would only reject it at import — too late, the files are in)."""
    src = _src_with(tmp_path, "future", api_version="1.0")  # backend contract is 0.1.x
    pkg = package.pack_directory(src, tmp_path / "p.ciarenplugin")
    with pytest.raises(InstallError, match="plugin-API"):
        install_ciarenplugin(pkg, install_dir=tmp_path / "i")


def test_install_rejects_incompatible_ciaren_version(tmp_path):
    src = _src_with(tmp_path, "needs-newer-app", ciaren=">=99")
    pkg = package.pack_directory(src, tmp_path / "p.ciarenplugin")
    with pytest.raises(InstallError, match="requires Ciaren"):
        install_ciarenplugin(pkg, install_dir=tmp_path / "i")


def test_install_directory_rejects_incompatible_api_version(tmp_path):
    src = _src_with(tmp_path, "future-dir", api_version="1.0")
    with pytest.raises(InstallError, match="plugin-API"):
        install_directory(src, install_dir=tmp_path / "i")


def test_incompatible_update_does_not_replace_working_install(tmp_path):
    """A force-install (the marketplace "Update" path) with an incompatible
    candidate must not delete/replace the compatible plugin already on disk."""
    good = _src_with(tmp_path, "good", version="1.0.0")
    good_pkg = package.pack_directory(good, tmp_path / "good.ciarenplugin")
    install_dir = tmp_path / "i"
    res = install_ciarenplugin(good_pkg, install_dir=install_dir)
    assert (res.location / "inst_plugin.py").is_file()

    bad = _src_with(tmp_path, "bad", version="2.0.0", api_version="1.0")
    bad_pkg = package.pack_directory(bad, tmp_path / "bad.ciarenplugin")
    with pytest.raises(InstallError, match="plugin-API"):
        install_ciarenplugin(bad_pkg, install_dir=install_dir, force=True)
    # The working install is untouched — still present at its original version.
    assert (res.location / "inst_plugin.py").is_file()
    manifest = json.loads((res.location / "ciaren-plugin.json").read_text(encoding="utf-8"))
    assert manifest["version"] == "1.0.0"


# -- case-colliding plugin ids (case-insensitive filesystems) ------------------


def test_install_rejects_case_colliding_id(tmp_path):
    """``community.Cased`` and ``community.cased`` are distinct plugin ids (and
    state/TOFU entries) but map to one directory on case-insensitive filesystems
    (Windows, macOS) — installing one must not silently rmtree the other's files.
    Rejected with or without force (the marketplace path always forces)."""
    a = _src_with(tmp_path, "cased-a", id="community.Cased")
    pkg_a = package.pack_directory(a, tmp_path / "a.ciarenplugin")
    install_dir = tmp_path / "i"
    res_a = install_ciarenplugin(pkg_a, install_dir=install_dir)

    b = _src_with(tmp_path, "cased-b", id="community.cased")
    pkg_b = package.pack_directory(b, tmp_path / "b.ciarenplugin")
    for force in (False, True):
        with pytest.raises(InstallError, match="letter case"):
            install_ciarenplugin(pkg_b, install_dir=install_dir, force=force)
    # The originally installed plugin is untouched.
    assert (res_a.location / "inst_plugin.py").is_file()
    manifest = json.loads((res_a.location / "ciaren-plugin.json").read_text(encoding="utf-8"))
    assert manifest["id"] == "community.Cased"


def test_install_directory_rejects_case_colliding_id(tmp_path):
    """The dev source-directory install path applies the same case guard."""
    a = _src_with(tmp_path, "cased-a", id="community.Cased")
    install_dir = tmp_path / "i"
    install_directory(a, install_dir=install_dir)
    b = _src_with(tmp_path, "cased-b", id="community.cased")
    with pytest.raises(InstallError, match="letter case"):
        install_directory(b, install_dir=install_dir, force=True)


def test_same_cased_reinstall_unaffected_by_case_guard(tmp_path):
    """The guard fires only on a case-mismatched sibling; a normal same-cased
    force reinstall (the update path) still proceeds."""
    a = _src_with(tmp_path, "cased-a", id="community.Cased")
    pkg = package.pack_directory(a, tmp_path / "a.ciarenplugin")
    install_dir = tmp_path / "i"
    install_ciarenplugin(pkg, install_dir=install_dir)
    res = install_ciarenplugin(pkg, install_dir=install_dir, force=True)
    assert (res.location / "inst_plugin.py").is_file()
