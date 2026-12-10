# SPDX-License-Identifier: AGPL-3.0-only
"""The PyPI long description must keep working links and images."""

import importlib.util
import sys
import types
from pathlib import Path

import pytest

_HOOK = Path(__file__).resolve().parents[1] / "hatch_metadata.py"
_BLOB = "https://github.com/ciaren-labs/Ciaren/blob/main"
_RAW = "https://raw.githubusercontent.com/ciaren-labs/Ciaren/main"


@pytest.fixture(scope="module")
def rewrite(monkeypatch_module):
    # hatchling exists only in the isolated build environment; the hook needs
    # nothing from it except the base class.
    interface = types.ModuleType("hatchling.metadata.plugin.interface")
    interface.MetadataHookInterface = object
    for name in ("hatchling", "hatchling.metadata", "hatchling.metadata.plugin"):
        monkeypatch_module.setitem(sys.modules, name, types.ModuleType(name))
    monkeypatch_module.setitem(sys.modules, interface.__name__, interface)
    spec = importlib.util.spec_from_file_location("hatch_metadata_under_test", _HOOK)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module._rewrite_repo_relative_links


@pytest.fixture(scope="module")
def monkeypatch_module():
    with pytest.MonkeyPatch.context() as patch:
        yield patch


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        ("[guide](docs/guide/docker.md)", f"[guide]({_BLOB}/docs/guide/docker.md)"),
        ("![canvas](./docs/img/canvas.png)", f"![canvas]({_RAW}/docs/img/canvas.png)"),
        ('<img src="docs/img/logo.svg">', f'<img src="{_RAW}/docs/img/logo.svg">'),
        ('<a href="LICENSE">', f'<a href="{_BLOB}/LICENSE">'),
        ("[install](#install)", "[install](https://github.com/ciaren-labs/Ciaren#install)"),
        ("[site](https://ciaren.dev)", "[site](https://ciaren.dev)"),
        ("[mail](mailto:security@example.com)", "[mail](mailto:security@example.com)"),
    ],
)
def test_readme_links_resolve_outside_the_repository(rewrite, source, expected):
    assert rewrite(source) == expected
