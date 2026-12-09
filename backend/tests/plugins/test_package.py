""".ciarenplugin packaging, digest determinism, and signature verification."""

from __future__ import annotations

import json
import logging
import zipfile

import pytest

from app.plugin_api import ServiceRegistry, signing
from app.plugins import package
from app.plugins.loader import load_plugins

_HAS_CRYPTO = signing.signing_available()

_MANIFEST = {
    "id": "community.pkg",
    "name": "Pkg Plugin",
    "version": "1.0.0",
    "entrypoint": "pkg_plugin:PkgPlugin",
    "permissions": [],
}


@pytest.fixture
def plugin_src(tmp_path):
    src = tmp_path / "src"
    src.mkdir()
    (src / "ciaren-plugin.json").write_text(json.dumps(_MANIFEST), encoding="utf-8")
    (src / "pkg_plugin.py").write_text("# plugin module\nPkgPlugin = object\n", encoding="utf-8")
    return src


def test_pack_directory_creates_readable_package(plugin_src, tmp_path):
    pkg = package.pack_directory(plugin_src, tmp_path / "out.ciarenplugin")
    assert pkg.is_file()
    manifest = package.read_manifest(pkg)
    assert manifest.id == "community.pkg"
    assert package.read_signature(pkg) is None  # unsigned


def test_pack_refuses_dir_without_manifest(tmp_path):
    (tmp_path / "empty").mkdir()
    with pytest.raises(package.PackageError):
        package.pack_directory(tmp_path / "empty", tmp_path / "out.ciarenplugin")


@pytest.mark.parametrize("member", ["ciaren-plugin.json", "ciaren-signature.json", "payload.dat"])
def test_package_limits_apply_before_member_reads(plugin_src, tmp_path, monkeypatch, member):
    pkg = tmp_path / "oversize.ciarenplugin"
    with zipfile.ZipFile(pkg, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for source in plugin_src.iterdir():
            if source.name != member:
                archive.write(source, source.name)
        archive.writestr(member, b"x" * 2048)
    monkeypatch.setattr(package, "MAX_ENTRY_BYTES", 1024, raising=False)
    original = zipfile.ZipFile.open
    reads = []

    def record_read(self, name, *args, **kwargs):
        reads.append(name.filename if isinstance(name, zipfile.ZipInfo) else name)
        return original(self, name, *args, **kwargs)

    monkeypatch.setattr(zipfile.ZipFile, "open", record_read)
    with pytest.raises(package.PackageError):
        package.verify_package(pkg)
    assert reads == []


@pytest.mark.parametrize(
    "names",
    [
        ("a<b.txt",),
        ('a"b.txt',),
        ("a>b.txt",),
        ("a|b.txt",),
        ("a?b.txt",),
        ("a*b.txt",),
        ("a\x1fb.txt",),
        ("nul .txt",),
        ("COM¹.txt",),
        ("LPT².txt",),
        ("CONIN$.txt",),
        ("CONOUT$.txt",),
        ("images/café.txt", "images/cafe\u0301.txt"),
        ("Images/a.txt", "images/b.txt"),
        ("café/a.txt", "cafe\u0301/b.txt"),
    ],
)
def test_manifest_read_rejects_nonportable_archive_names(plugin_src, tmp_path, names):
    pkg = package.pack_directory(plugin_src, tmp_path / "nonportable.ciarenplugin")
    with zipfile.ZipFile(pkg, "a") as archive:
        for name in names:
            archive.writestr(name, b"example")

    with pytest.raises(package.PackageError, match="path in package"):
        package.read_manifest(pkg)


def test_manifest_read_rejects_backslash_normalized_by_zipfile(plugin_src, tmp_path, monkeypatch):
    pkg = package.pack_directory(plugin_src, tmp_path / "backslash.ciarenplugin")
    info = zipfile.ZipInfo("images/sample.txt")
    info.filename = "images\\sample.txt"  # Write the raw name even on Windows.
    with zipfile.ZipFile(pkg, "a") as archive:
        archive.writestr(info, b"example")

    original_init = zipfile.ZipInfo.__init__

    def windows_init(self, filename, *args):
        original_init(self, filename, *args)
        self.filename = self.filename.replace("\\", "/")

    monkeypatch.setattr(zipfile.ZipInfo, "__init__", windows_init)
    with pytest.raises(package.PackageError, match="unsafe path in package"):
        package.read_manifest(pkg)


@pytest.mark.parametrize("compression", [zipfile.ZIP_BZIP2, zipfile.ZIP_LZMA])
def test_manifest_read_rejects_unsupported_compression(plugin_src, tmp_path, compression):
    pkg = package.pack_directory(plugin_src, tmp_path / "compression.ciarenplugin")
    with zipfile.ZipFile(pkg, "a") as archive:
        archive.writestr("payload.dat", b"example", compress_type=compression)

    with pytest.raises(package.PackageError, match="compression"):
        package.read_manifest(pkg)


@pytest.mark.parametrize("declared_entries", [1, 2])
def test_package_counts_central_entries_before_opening_zip(plugin_src, tmp_path, monkeypatch, declared_entries):
    pkg = package.pack_directory(plugin_src, tmp_path / "count.ciarenplugin")
    data = bytearray(pkg.read_bytes())
    data[-14:-12] = data[-12:-10] = declared_entries.to_bytes(2, "little")
    pkg.write_bytes(data)
    monkeypatch.setattr(package, "MAX_ENTRIES", 1)

    def unexpected_constructor(*args, **kwargs):
        pytest.fail("entry counts must be checked before opening the ZIP")

    monkeypatch.setattr(package, "ZipFile", unexpected_constructor)
    with pytest.raises(package.PackageError, match="too many entries"):
        package.read_manifest(pkg)


def test_package_limits_central_directory_bytes_before_opening_zip(plugin_src, tmp_path, monkeypatch):
    pkg = package.pack_directory(plugin_src, tmp_path / "directory-size.ciarenplugin")
    monkeypatch.setattr(package, "MAX_CENTRAL_DIRECTORY_BYTES", 100, raising=False)

    def unexpected_constructor(*args, **kwargs):
        pytest.fail("central directory byte count must be checked before opening the ZIP")

    monkeypatch.setattr(package, "ZipFile", unexpected_constructor)
    with pytest.raises(package.PackageError, match="central directory is too large"):
        package.read_manifest(pkg)


@pytest.mark.parametrize("layout", ["zip64", "split"])
def test_manifest_read_rejects_unsupported_archive_layout(plugin_src, tmp_path, monkeypatch, layout):
    if layout == "zip64":
        monkeypatch.setattr(zipfile, "ZIP64_LIMIT", 64)
    pkg = package.pack_directory(plugin_src, tmp_path / "layout.ciarenplugin")
    if layout == "split":
        data = bytearray(pkg.read_bytes())
        data[-18:-16] = b"\x01\x00"  # EOCD disk number.
        pkg.write_bytes(data)

    with pytest.raises(package.PackageError, match="ZIP64|split plugin archive"):
        package.read_manifest(pkg)


def test_digest_accepts_archive_comment_and_explicit_directory(plugin_src, tmp_path):
    pkg = package.pack_directory(plugin_src, tmp_path / "comment.ciarenplugin")
    with zipfile.ZipFile(pkg, "a") as archive:
        archive.writestr("assets/info.txt", b"example")
    digest = package.compute_package_digest(pkg)
    with zipfile.ZipFile(pkg, "a") as archive:
        archive.comment = b"example archive comment"
        archive.mkdir("assets/")
    assert package.compute_package_digest(pkg) == digest


@pytest.mark.parametrize("member", [package.MANIFEST_FILENAME, package.SIGNATURE_FILENAME])
def test_metadata_size_is_checked_before_reading_members(plugin_src, tmp_path, monkeypatch, member):
    pkg = package.pack_directory(plugin_src, tmp_path / "metadata.ciarenplugin")
    _add_entry(pkg, member, b" " * 2048 + b"{}")
    monkeypatch.setattr(package, "MAX_METADATA_BYTES", 1024, raising=False)

    def unexpected_read(*args, **kwargs):
        pytest.fail("metadata size must be checked before reading any members")

    monkeypatch.setattr(zipfile.ZipFile, "open", unexpected_read)
    with pytest.raises(package.PackageError, match=f"{member}.*too large"):
        package.verify_package(pkg, trusted_keys={})


@pytest.mark.parametrize(
    ("reader", "member"),
    [
        (package.read_manifest, package.MANIFEST_FILENAME),
        (package.read_signature, package.SIGNATURE_FILENAME),
        (package.verify_package, package.SIGNATURE_FILENAME),
    ],
)
def test_package_metadata_reads_are_bounded(plugin_src, tmp_path, monkeypatch, reader, member):
    pkg = package.pack_directory(plugin_src, tmp_path / "bounded-metadata.ciarenplugin")
    digest = package.compute_package_digest(pkg)
    _add_entry(pkg, package.SIGNATURE_FILENAME, json.dumps({"digest": digest, "signature": "00"}))
    monkeypatch.setattr(package, "MAX_METADATA_BYTES", 1024)
    original = zipfile.ZipExtFile.read
    reads = []

    def record_read(self, size=-1):
        if self.name == member:
            reads.append(size)
        return original(self, size)

    monkeypatch.setattr(zipfile.ZipExtFile, "read", record_read)
    if reader is package.verify_package:
        reader(pkg, trusted_keys={})
    else:
        reader(pkg)
    assert reads
    assert all(0 < size <= 1025 for size in reads)


def test_bad_member_crc_is_a_package_error(plugin_src, tmp_path):
    pkg = tmp_path / "bad-crc.ciarenplugin"
    with zipfile.ZipFile(pkg, "w") as archive:
        for source in plugin_src.iterdir():
            archive.write(source, source.name)
    pkg.write_bytes(pkg.read_bytes().replace(b"# plugin module", b"# plugin Module"))

    with pytest.raises(package.PackageError, match="CRC"):
        package.verify_package(pkg, trusted_keys={})


@pytest.mark.parametrize(
    ("reader", "member", "data"),
    [
        (package.read_manifest, package.MANIFEST_FILENAME, b"\xff"),
        (package.read_manifest, package.MANIFEST_FILENAME, b"{}"),
        (package.read_signature, package.SIGNATURE_FILENAME, b"\xff"),
    ],
)
def test_invalid_metadata_is_a_package_error(plugin_src, tmp_path, reader, member, data):
    pkg = package.pack_directory(plugin_src, tmp_path / "bad-metadata.ciarenplugin")
    _add_entry(pkg, member, data)

    with pytest.raises(package.PackageError, match=member):
        reader(pkg)


def test_digest_is_deterministic(plugin_src, tmp_path):
    a = package.pack_directory(plugin_src, tmp_path / "a.ciarenplugin")
    b = package.pack_directory(plugin_src, tmp_path / "b.ciarenplugin")
    assert package.compute_package_digest(a) == package.compute_package_digest(b)


@pytest.mark.parametrize(
    ("limit", "value", "message"),
    [
        ("MAX_ENTRY_BYTES", 16, "file is too large"),
        ("MAX_ENTRIES", 1, "too many entries"),
        ("MAX_TOTAL_BYTES", 150, "maximum uncompressed size"),
        ("MAX_METADATA_BYTES", 16, "file is too large"),
    ],
)
def test_installed_tree_digest_has_size_and_count_limits(plugin_src, monkeypatch, limit, value, message):
    # Make both files smaller than the aggregate cap but larger together.
    (plugin_src / "pkg_plugin.py").write_bytes(b"#" * 100)
    monkeypatch.setattr(package, limit, value)

    with pytest.raises(OSError, match=message):
        package.compute_directory_digest(plugin_src)


def test_installed_manifest_digest_has_size_limit(plugin_src, monkeypatch):
    monkeypatch.setattr(package, "MAX_METADATA_BYTES", 16)

    with pytest.raises(OSError, match="manifest is too large"):
        package.compute_manifest_digest(plugin_src / package.MANIFEST_FILENAME)


def test_loader_rejects_large_manifest_before_parsing(plugin_src, monkeypatch):
    manifest = plugin_src / package.MANIFEST_FILENAME
    manifest.write_bytes(b"!" * 129)
    monkeypatch.setattr(package, "MAX_METADATA_BYTES", 128)

    result = load_plugins(ServiceRegistry(), plugin_dirs=[plugin_src.parent], include_entry_points=False)

    assert len(result.errors) == 1
    assert "manifest is too large" in result.errors[0].error


def test_verify_unsigned_package(plugin_src, tmp_path):
    pkg = package.pack_directory(plugin_src, tmp_path / "out.ciarenplugin")
    result = package.verify_package(pkg, trusted_keys={})
    assert result.outcome == "unsigned"
    assert result.ok is True  # unsigned is acceptable (installer may still require trusted)


def _add_entry(pkg, name, data):
    """Append a raw entry to an existing .ciarenplugin (repacking the zip)."""
    with zipfile.ZipFile(pkg) as zf:
        entries = [(n, zf.read(n)) for n in zf.namelist() if n != name]
    with zipfile.ZipFile(pkg, "w", zipfile.ZIP_DEFLATED) as zf:
        for n, d in entries:
            zf.writestr(n, d)
        zf.writestr(name, data)


def test_malformed_signature_is_rejected_as_package_error(plugin_src, tmp_path):
    """A signature file that is not valid JSON (or not a valid signature schema)
    must surface as a clean PackageError, not an uncaught 500 from json/pydantic."""
    pkg = package.pack_directory(plugin_src, tmp_path / "out.ciarenplugin")
    _add_entry(pkg, package.SIGNATURE_FILENAME, "{not valid json")
    with pytest.raises(package.PackageError):
        package.read_signature(pkg)
    with pytest.raises(package.PackageError):
        package.verify_package(pkg, trusted_keys={})

    # Valid JSON but missing required fields is also a malformed signature.
    _add_entry(pkg, package.SIGNATURE_FILENAME, json.dumps({"algorithm": "ed25519"}))
    with pytest.raises(package.PackageError):
        package.verify_package(pkg, trusted_keys={})


def test_read_manifest_rejects_non_zip(tmp_path):
    bogus = tmp_path / "bad.ciarenplugin"
    bogus.write_text("not a zip", encoding="utf-8")
    with pytest.raises(package.PackageError):
        package.read_manifest(bogus)


@pytest.mark.skipif(not _HAS_CRYPTO, reason="cryptography not installed")
def test_sign_then_verify_trusted(plugin_src, tmp_path):
    pkg = package.pack_directory(plugin_src, tmp_path / "out.ciarenplugin")
    priv, pub = signing.generate_keypair()
    sig = package.sign_package(pkg, priv, key_id="kid-1", publisher="acme")

    # Untrusted: signed but the key isn't in trusted set.
    untrusted = package.verify_package(pkg, trusted_keys={})
    assert untrusted.outcome == "untrusted"
    assert untrusted.ok is True

    # Trusted: key registered under its key_id.
    trusted = package.verify_package(pkg, trusted_keys={"kid-1": pub})
    assert trusted.outcome == "trusted"
    assert trusted.publisher == "acme"
    assert sig.digest == trusted.digest


@pytest.mark.skipif(not _HAS_CRYPTO, reason="cryptography not installed")
def test_tampered_package_is_invalid(plugin_src, tmp_path):
    pkg = package.pack_directory(plugin_src, tmp_path / "out.ciarenplugin")
    priv, pub = signing.generate_keypair()
    package.sign_package(pkg, priv, key_id="kid-1")

    # Tamper: rewrite the archive with a modified file but keep the old signature.
    with zipfile.ZipFile(pkg) as zf:
        entries = {n: zf.read(n) for n in zf.namelist()}
    entries["pkg_plugin.py"] = b"# TAMPERED\n"
    with zipfile.ZipFile(pkg, "w") as zf:
        for name, data in entries.items():
            zf.writestr(name, data)

    result = package.verify_package(pkg, trusted_keys={"kid-1": pub})
    assert result.outcome == "invalid"
    assert result.ok is False


@pytest.mark.skipif(not _HAS_CRYPTO, reason="cryptography not installed")
def test_wrong_key_signature_is_invalid(plugin_src, tmp_path):
    pkg = package.pack_directory(plugin_src, tmp_path / "out.ciarenplugin")
    priv, _ = signing.generate_keypair()
    package.sign_package(pkg, priv, key_id="kid-1")
    # Trust kid-1 but map it to a DIFFERENT public key → signature won't verify.
    _, other_pub = signing.generate_keypair()
    result = package.verify_package(pkg, trusted_keys={"kid-1": other_pub})
    assert result.outcome == "invalid"


@pytest.mark.skipif(not _HAS_CRYPTO, reason="cryptography not installed")
def test_publisher_is_not_a_trust_fallback(plugin_src, tmp_path):
    # Trust is keyed strictly by key_id; the attacker-controlled publisher name
    # must NOT select a trusted key (the removed fallback).
    pkg = package.pack_directory(plugin_src, tmp_path / "out.ciarenplugin")
    priv, pub = signing.generate_keypair()
    package.sign_package(pkg, priv, key_id="kid-1", publisher="acme")
    # The pub key is trusted only under the publisher name, never under key_id.
    result = package.verify_package(pkg, trusted_keys={"acme": pub})
    assert result.outcome == "untrusted"


@pytest.mark.skipif(not _HAS_CRYPTO, reason="cryptography not installed")
def test_relabelling_signer_metadata_breaks_signature(plugin_src, tmp_path):
    # The signature binds key_id/publisher, so taking a validly-signed package and
    # relabelling who signed it (to impersonate a trusted key) is rejected.
    pkg = package.pack_directory(plugin_src, tmp_path / "out.ciarenplugin")
    priv, pub = signing.generate_keypair()
    package.sign_package(pkg, priv, key_id="real-kid", publisher="real")

    sig = package.read_signature(pkg)
    assert sig is not None
    forged = sig.model_copy(update={"key_id": "trusted-kid", "publisher": "official"})
    with zipfile.ZipFile(pkg) as zf:
        entries = {n: zf.read(n) for n in zf.namelist() if n != package.SIGNATURE_FILENAME}
    with zipfile.ZipFile(pkg, "w") as zf:
        for n, d in entries.items():
            zf.writestr(n, d)
        zf.writestr(package.SIGNATURE_FILENAME, forged.model_dump_json())

    # Even though the digest still matches, the signature no longer covers the
    # relabelled metadata, so verifying against the impersonated key fails.
    result = package.verify_package(pkg, trusted_keys={"trusted-kid": pub})
    assert result.outcome == "invalid"


def test_pack_compiled_ships_bytecode_not_source(tmp_path):
    src = tmp_path / "src"
    pkg_dir = src / "compiled_plugin"
    pkg_dir.mkdir(parents=True)
    (src / "ciaren-plugin.json").write_text(
        json.dumps({**_MANIFEST, "entrypoint": "compiled_plugin:CompiledPlugin"}), encoding="utf-8"
    )
    (pkg_dir / "__init__.py").write_text("from .impl import CompiledPlugin\n", encoding="utf-8")
    (pkg_dir / "impl.py").write_text("CompiledPlugin = object\n", encoding="utf-8")

    pkg = package.pack_directory(src, tmp_path / "out.ciarenplugin", compile_python=True)
    with zipfile.ZipFile(pkg) as zf:
        names = set(zf.namelist())
    # No .py source ships; the compiled .pyc takes its place at the import path.
    assert not any(n.endswith(".py") for n in names)
    assert "compiled_plugin/__init__.pyc" in names
    assert "compiled_plugin/impl.pyc" in names
    assert "ciaren-plugin.json" in names  # non-Python assets untouched


def test_pack_compiled_pyc_is_importable(tmp_path):
    # Install the compiled package and confirm Python imports the bare .pyc with no
    # source present — i.e. the loader's importlib path still works.
    import importlib
    import sys

    src = tmp_path / "src"
    pkg_dir = src / "byc_plugin"
    pkg_dir.mkdir(parents=True)
    (src / "ciaren-plugin.json").write_text(json.dumps(_MANIFEST), encoding="utf-8")
    (pkg_dir / "__init__.py").write_text("VALUE = 41\n", encoding="utf-8")
    (pkg_dir / "thing.py").write_text("def answer():\n    return 42\n", encoding="utf-8")

    pkg = package.pack_directory(src, tmp_path / "out.ciarenplugin", compile_python=True)
    install_root = tmp_path / "installed"
    install_root.mkdir()
    with zipfile.ZipFile(pkg) as zf:
        zf.extractall(install_root)

    sys.path.insert(0, str(install_root))
    try:
        mod = importlib.import_module("byc_plugin.thing")
        assert mod.answer() == 42
        assert importlib.import_module("byc_plugin").VALUE == 41
    finally:
        sys.path.remove(str(install_root))
        for name in [n for n in sys.modules if n.startswith("byc_plugin")]:
            del sys.modules[name]


# -- trusted-keys config shape validation --------------------------------------
#
# Both sources parse as *valid* JSON of the wrong shape more easily than one
# would hope (a list, a string, non-string values); the stated behavior is
# log-and-ignore, never an exception that breaks verify/install with a 500.


def _isolate_home(monkeypatch, tmp_path):
    """Point Path.home() at tmp so the developer's real ~/.ciaren/trusted_keys.json
    can't leak into (or be affected by) these tests."""
    monkeypatch.setattr(package.Path, "home", classmethod(lambda cls: tmp_path))


def test_trusted_keys_env_json_array_is_ignored(monkeypatch, tmp_path, caplog):
    _isolate_home(monkeypatch, tmp_path)
    monkeypatch.setenv(package.TRUSTED_KEYS_ENV, '["a", "b"]')  # valid JSON, wrong shape
    with caplog.at_level(logging.WARNING, logger="app.plugins.package"):
        keys = package.load_trusted_keys()  # must not raise
    assert "a" not in keys and "b" not in keys
    assert any("CIAREN_TRUSTED_PLUGIN_KEYS" in r.message for r in caplog.records)


def test_trusted_keys_env_non_string_values_are_ignored(monkeypatch, tmp_path, caplog):
    _isolate_home(monkeypatch, tmp_path)
    monkeypatch.setenv(package.TRUSTED_KEYS_ENV, '{"kid": 123}')  # object, but not str -> str
    with caplog.at_level(logging.WARNING, logger="app.plugins.package"):
        keys = package.load_trusted_keys()
    assert "kid" not in keys
    assert any("CIAREN_TRUSTED_PLUGIN_KEYS" in r.message for r in caplog.records)


def test_trusted_keys_file_json_array_is_ignored(monkeypatch, tmp_path, caplog):
    _isolate_home(monkeypatch, tmp_path)
    monkeypatch.delenv(package.TRUSTED_KEYS_ENV, raising=False)
    keys_file = tmp_path / ".ciaren" / "trusted_keys.json"
    keys_file.parent.mkdir(parents=True)
    keys_file.write_text("[1, 2, 3]", encoding="utf-8")  # valid JSON, wrong shape
    with caplog.at_level(logging.WARNING, logger="app.plugins.package"):
        keys = package.load_trusted_keys()  # must not raise
    assert keys == dict(package.OFFICIAL_PUBLISHER_KEYS)
    assert any("trusted-keys file" in r.message for r in caplog.records)


def test_trusted_keys_well_formed_sources_still_load(monkeypatch, tmp_path):
    _isolate_home(monkeypatch, tmp_path)
    keys_file = tmp_path / ".ciaren" / "trusted_keys.json"
    keys_file.parent.mkdir(parents=True)
    keys_file.write_text(json.dumps({"file-key": "aa" * 32}), encoding="utf-8")
    monkeypatch.setenv(package.TRUSTED_KEYS_ENV, json.dumps({"env-key": "bb" * 32}))
    keys = package.load_trusted_keys()
    assert keys["file-key"] == "aa" * 32
    assert keys["env-key"] == "bb" * 32


def test_official_pinned_keys_cannot_be_overridden(monkeypatch, tmp_path):
    """A pinned official key is always present, and user config (env/file) can add
    keys but never replace an official key id — that's what a key-substitution
    attack would look like."""
    monkeypatch.setattr(package, "OFFICIAL_PUBLISHER_KEYS", {"ciaren-official": "aa" * 32})
    monkeypatch.setenv(
        package.TRUSTED_KEYS_ENV,
        json.dumps({"ciaren-official": "bb" * 32, "community-key": "cc" * 32}),
    )
    keys = package.load_trusted_keys()
    assert keys["ciaren-official"] == "aa" * 32  # pinned value wins
    assert keys["community-key"] == "cc" * 32  # additions still work
