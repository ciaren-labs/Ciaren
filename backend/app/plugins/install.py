# SPDX-License-Identifier: AGPL-3.0-only
"""Install and uninstall plugins from ``.ciarenplugin`` packages (or source dirs).

Installation extracts a verified package into the user plugin directory
(``~/.ciaren/plugins`` by default, a directory the loader already scans), so
the plugin is picked up on the next registry build. Verification runs *before*
extraction: a tampered/invalid package is always refused, and ``require_trusted``
refuses anything not signed by a trusted key.
"""

from __future__ import annotations

import json
import os
import shutil
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from zipfile import ZipFile

from packaging.version import InvalidVersion, Version

from app.plugin_api import PLUGIN_API_VERSION, PluginManifest, validate_manifest
from app.plugins import package as package_format
from app.plugins.package import (
    MANIFEST_FILENAME,
    PackageError,
    VerifyResult,
    compute_directory_digest,
    compute_manifest_digest,
    is_portable_component,
    read_manifest,
    validate_archive,
    verify_package,
)
from app.version import ciaren_version

INSTALL_DIR_ENV = "CIAREN_PLUGIN_INSTALL_DIR"


class InstallError(RuntimeError):
    """Raised when a plugin cannot be installed (bad package, untrusted, exists)."""


class _RecoveryRequired(InstallError):
    """Publication rollback failed; its private backup must be retained."""


@contextmanager
def _installation_workspace(base: Path) -> Iterator[Path]:
    staging = Path(tempfile.mkdtemp(prefix=".ciaren-install-", dir=base))
    preserve = False
    try:
        yield staging
    except _RecoveryRequired:
        preserve = True
        raise
    finally:
        if not preserve:
            shutil.rmtree(staging)


@dataclass
class InstallResult:
    plugin_id: str
    location: Path
    verification: VerifyResult


def user_plugins_dir() -> Path:
    """Directory new plugins are installed into. ``CIAREN_PLUGIN_INSTALL_DIR``
    overrides the default ``~/.ciaren/plugins`` (which the loader scans)."""
    override = os.environ.get(INSTALL_DIR_ENV)
    return Path(override).expanduser() if override else Path.home() / ".ciaren" / "plugins"


def _safe_target_name(plugin_id: str) -> str:
    """A filesystem-safe directory name for a plugin id (ids may contain dots).

    The mapping must be **injective** — silently rewriting ``a/b`` and ``a_b`` to
    the same name would let one plugin id clobber another's install dir — so we
    reject any id with characters outside ``[A-Za-z0-9._-]`` rather than rewrite.
    """
    if (
        not plugin_id.isascii()
        or not is_portable_component(plugin_id)
        or not all(c.isalnum() or c in "._-" for c in plugin_id)
    ):
        raise InstallError(f"invalid plugin id for installation: {plugin_id!r}")
    return plugin_id


def _reject_case_collision(base: Path, name: str) -> None:
    """Refuse an install whose target directory name differs from an existing
    sibling's only by case. Plugin ids — and their state/TOFU entries — are
    case-sensitive, but the install target is a real directory and common
    filesystems (Windows, macOS) are case-insensitive: there, installing ``foo``
    would ``rmtree`` ``Foo``'s files (the marketplace path always forces) while
    both keep distinct state entries. Rejected on every platform so a package set
    that installs on Linux never breaks elsewhere. Same-cased reinstalls are
    unaffected."""
    if not base.is_dir():
        return
    siblings = [p.name for p in base.iterdir()]
    for existing in siblings:
        if existing != name and existing.casefold().upper() == name.casefold().upper():
            raise InstallError(
                f"cannot install {name!r}: {existing!r} is already installed and the two ids "
                f"differ only by letter case, so they would share one install directory on a "
                f"case-insensitive filesystem; uninstall {existing!r} first"
            )


def _extract_safely(zf: ZipFile, target: Path) -> None:
    """Extract every entry under ``target``, rejecting path traversal (zip-slip),
    symlink entries, and oversized/too-many entries (zip-bomb)."""
    target = target.resolve()
    for info in validate_archive(zf):
        if info.is_dir():
            continue
        name = info.filename
        # Defense in depth: extraction is into a private, initially empty tree.
        dest = (target / name).resolve()
        if not str(dest).startswith(str(target) + os.sep) and dest != target:
            raise InstallError(f"unsafe path in package: {name!r}")
        if dest.relative_to(target).as_posix() != name:
            raise InstallError(f"filesystem alias in package path: {name!r}")
        dest.parent.mkdir(parents=True, exist_ok=True)
        with zf.open(info) as source, dest.open("xb") as output:
            shutil.copyfileobj(source, output, length=1024 * 1024)


def _ensure_compatible(manifest: PluginManifest) -> None:
    """Refuse a plugin the running host cannot load — *before* touching the install
    directory. This mirrors the loader's compatibility gate (app ``ciaren`` spec +
    plugin-contract ``api_version``), but the loader only guards runtime import: it
    can't stop a force-install/marketplace-update from ``shutil.rmtree``-ing a
    working plugin and dropping an incompatible one that then fails to load. Checking
    here keeps a bad update from replacing the existing install at all."""
    if not manifest.is_compatible_with(ciaren_version()):
        raise InstallError(
            f"refusing to install {manifest.id!r}: requires Ciaren {manifest.ciaren!r}, running {ciaren_version()}"
        )
    if not manifest.is_api_compatible_with(PLUGIN_API_VERSION):
        raise InstallError(
            f"refusing to install {manifest.id!r}: targets plugin-API {manifest.api_version}, "
            f"backend provides {PLUGIN_API_VERSION}"
        )


def _record_install_state(
    plugin_id: str, verification: VerifyResult, manifest_digest: str = "", code_digest: str = ""
) -> None:
    """Persist how the package verified (trust badge) and enforce TOFU signer
    pinning: a plugin id is claimable, so approval the user gave to one publisher's
    code must not silently carry over to a replacement.

    Approval survives a reinstall **only** when the new package is provably the
    same verified public key as the previous trusted install. Everything else
    is treated as a possible publisher swap and withdraws approval: a different
    key, an unsigned replacement (no identity to
    pin to, so re-approval is required even for unsigned-over-unsigned), or a
    downgrade away from a trusted signature. In those cases the plugin drops back
    to pending and its new code stays un-imported until the user re-approves it."""
    from app.plugins.state import PluginStateStore

    state = PluginStateStore()
    prev = state.entry(plugin_id)
    if prev is not None and prev.approved:
        same_signer = (
            prev.signature == verification.outcome == "trusted"
            and bool(verification.signer_fingerprint)
            and verification.signer_fingerprint == prev.signer_fingerprint
            and verification.key_id == prev.key_id
        )
        if not same_signer:
            state.set_approved(plugin_id, False)
    state.set_signature(
        plugin_id, verification.outcome, key_id=verification.key_id, signer_fingerprint=verification.signer_fingerprint
    )
    # Pin the installed manifest so the loader can detect a post-install manifest
    # edit (the license/permission-gate bypass), and the installed code tree so it
    # can detect a post-install code edit (the signature is only verified at
    # install; without this pin a .py swapped on disk later would still run with
    # the recorded trust badge). A source-directory install passes "" for both,
    # which the loader reads as "nothing to verify" and skips — dev installs are
    # deliberately editable.
    state.set_manifest_digest(plugin_id, manifest_digest)
    state.set_code_digest(plugin_id, code_digest)
    state.save()


def install_ciarenplugin(
    package_path: str | os.PathLike[str],
    *,
    install_dir: Path | None = None,
    require_trusted: bool = False,
    trusted_keys: dict[str, str] | None = None,
    force: bool = False,
    expected_digest: str | None = None,
    expected_plugin_id: str | None = None,
    expected_version: str | None = None,
) -> InstallResult:
    """Verify and install a ``.ciarenplugin``. Returns where it landed + the
    verification result. Raises :class:`InstallError` on a bad/untrusted package
    or an existing install (unless ``force``)."""
    base = install_dir or user_plugins_dir()
    base.mkdir(parents=True, exist_ok=True)
    # The loader scans only immediate children with manifests. Keep the snapshot,
    # staged payload and rollback tree one level below this private directory.
    with _installation_workspace(base) as staging:
        snapshot = staging / "package.zip"
        with open(package_path, "rb") as source, snapshot.open("xb") as destination:
            total = 0
            while chunk := source.read(1024 * 1024):
                total += len(chunk)
                if total > package_format.MAX_TOTAL_BYTES:
                    raise InstallError("package exceeds the maximum archive size")
                destination.write(chunk)
        try:
            manifest = read_manifest(snapshot)
            if expected_plugin_id is not None and manifest.id != expected_plugin_id:
                raise InstallError("package identity does not match the selected catalog plugin")
            if expected_version is not None:
                try:
                    matches_version = Version(manifest.version) == Version(expected_version)
                except InvalidVersion as exc:
                    raise InstallError("catalog or package version is invalid") from exc
                if not matches_version:
                    raise InstallError("package version does not match the selected catalog release")
            result = verify_package(snapshot, trusted_keys)
            if not result.ok:
                raise InstallError(f"refusing to install {manifest.id!r}: {result.reason}")
            if expected_digest is not None and result.digest != expected_digest:
                raise InstallError("package digest does not match the expected catalog digest")
            if require_trusted and result.outcome != "trusted":
                raise InstallError(
                    f"refusing to install {manifest.id!r}: not signed by a trusted key ({result.reason})"
                )
            _ensure_compatible(manifest)
            target = base / _safe_target_name(manifest.id)
            _reject_case_collision(base, target.name)
            if target.exists() and not force:
                raise InstallError(f"{manifest.id!r} is already installed at {target}; pass force to overwrite")
            payload = staging / "payload"
            payload.mkdir()
            with package_format.open_package(snapshot) as zf:
                _extract_safely(zf, payload)
            _publish_install(manifest.id, payload, target, staging / "previous", result, pinned=True, force=force)
        except PackageError as exc:
            raise InstallError(str(exc)) from exc
    return InstallResult(plugin_id=manifest.id, location=target, verification=result)


def _publish_install(
    plugin_id: str, payload: Path, target: Path, backup: Path, verification: VerifyResult, *, pinned: bool, force: bool
) -> None:
    """Publish only a complete tree, restoring the old one if state save fails."""
    manifest_digest = compute_manifest_digest(payload / MANIFEST_FILENAME) if pinned else ""
    code_digest = compute_directory_digest(payload) if pinned else ""
    from app.plugins.loader import withdraw_plugin_imports
    from app.plugins.state import PluginStateStore, plugin_state_lock

    with plugin_state_lock():
        _reject_case_collision(target.parent, target.name)
        previous = target.exists()
        if previous and not force:
            raise InstallError(f"{plugin_id!r} is already installed; pass force to overwrite")
        previous_state = PluginStateStore().entry(plugin_id)
        # Commit the new gate before exposing any replacement bytes. A crash
        # during publication can leave a missing/gated plugin, never new code
        # with the previous publisher's approval.
        _record_install_state(plugin_id, verification, manifest_digest, code_digest)
        withdraw_plugin_imports(target)
        try:
            if previous:
                target.rename(backup)
            payload.rename(target)
        except BaseException as publication_error:
            try:
                if backup.exists():
                    backup.rename(target)
                restored = PluginStateStore()
                restored.restore_entry(plugin_id, previous_state)
                restored.save()
            except Exception as recovery_error:
                # Do not let workspace cleanup destroy the only previous copy.
                raise _RecoveryRequired(
                    f"plugin publication failed ({publication_error}); recovery files retained at {backup.parent}"
                ) from recovery_error
            raise


def install_directory(
    src_dir: str | os.PathLike[str],
    *,
    install_dir: Path | None = None,
    force: bool = False,
) -> InstallResult:
    """Install a plugin from an unpacked source directory (dev convenience)."""
    src = Path(src_dir)
    if not (src / MANIFEST_FILENAME).is_file():
        raise PackageError(f"{src} has no {MANIFEST_FILENAME}")
    manifest = read_manifest_from_dir(src)
    _ensure_compatible(manifest)  # before we replace any existing install
    base = install_dir or user_plugins_dir()
    target = base / _safe_target_name(manifest.id)
    _reject_case_collision(base, target.name)  # before exists(): case-blind on Windows/macOS
    if target.exists() and not force:
        raise InstallError(f"{manifest.id!r} is already installed at {target}; pass force to overwrite")
    verification = VerifyResult("unsigned", "", signed=False, reason="installed from source directory")
    base.mkdir(parents=True, exist_ok=True)
    with _installation_workspace(base) as staging:
        payload = staging / "payload"
        shutil.copytree(src, payload, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
        _publish_install(manifest.id, payload, target, staging / "previous", verification, pinned=False, force=force)
    return InstallResult(plugin_id=manifest.id, location=target, verification=verification)


def read_manifest_from_dir(src: Path) -> PluginManifest:
    return validate_manifest(json.loads((src / MANIFEST_FILENAME).read_text(encoding="utf-8")))


def installed_location(plugin_id: str, *, install_dir: Path | None = None) -> Path | None:
    """The managed install directory for ``plugin_id`` if it exists on disk — i.e.
    the plugin was installed through the install flow and can be uninstalled.
    Returns ``None`` for a dev-dir (``CIAREN_PLUGINS_DIR``) or entry-point plugin,
    which live outside the managed dir and must be removed by other means."""
    base = install_dir or user_plugins_dir()
    try:
        target = base / _safe_target_name(plugin_id)
        _reject_case_collision(base, target.name)
    except InstallError:
        return None
    return target if target.is_dir() else None


def uninstall_plugin(plugin_id: str, *, install_dir: Path | None = None) -> bool:
    """Remove an installed plugin's directory. Returns True if something was
    removed. Also forgets its persisted state (enable/grants)."""
    base = install_dir or user_plugins_dir()
    target = base / _safe_target_name(plugin_id)
    from app.plugins.loader import withdraw_plugin_imports
    from app.plugins.state import PluginStateStore, plugin_state_lock

    with plugin_state_lock():
        _reject_case_collision(base, target.name)
        state = PluginStateStore()
        state.forget(plugin_id)
        state.save()
        withdraw_plugin_imports(target)
        if target.is_dir():
            shutil.rmtree(target)
            return True
    return False
