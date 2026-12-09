"""Hatchling metadata hook: inline the repo-root README as the package's long description.

The README lives at the repo root (documenting the whole monorepo), not inside
``backend/``, which is the packaging root. Referencing it as a static
``project.readme = "../README.md"`` path fails: hatchling embeds a literal
``../README.md`` member path in the sdist (a path escaping the archive root,
which tar/zip readers reject or strip), and pip's isolated wheel-from-sdist
build can't see outside the sdist's own tree either way. Reading the content
here and inlining it as text sidesteps both: the description text ends up
directly in the package metadata, with no on-disk reference at install time.
"""

from __future__ import annotations

import re
from pathlib import Path

from hatchling.metadata.plugin.interface import MetadataHookInterface

_REPO = "https://github.com/ciaren-labs/Ciaren"
_REPO_BLOB = f"{_REPO}/blob/main"
_REPO_RAW = "https://raw.githubusercontent.com/ciaren-labs/Ciaren/main"
# A scheme (https:, mailto:), a protocol-relative or a site-root path.
_ABSOLUTE = re.compile(r"^(?:[a-zA-Z][a-zA-Z0-9+.-]*:|/)")
_IMAGE = re.compile(r"\.(?:png|jpe?g|gif|svg|webp)$", re.IGNORECASE)
# `[text](target)` and `![alt](target)`; targets in the README contain no spaces.
_MARKDOWN_TARGET = re.compile(r"\]\(([^)\s]+)\)")
_HTML_TARGET = re.compile(r'\b(src|href|srcset)="([^"\s]+)"')


class ReadmeMetadataHook(MetadataHookInterface):
    PLUGIN_NAME = "custom"

    def update(self, metadata: dict) -> None:
        readme = next(
            (
                candidate
                for candidate in (Path(self.root).parent / "README.md", Path(self.root) / "README.md")
                if candidate.is_file()
            ),
            None,
        )
        if readme is None:
            metadata["readme"] = {
                "content-type": "text/markdown",
                "text": "Ciaren is a local-first visual platform for building data and ML workflows.",
            }
            return
        text = readme.read_text(encoding="utf-8")
        metadata["readme"] = {
            "content-type": "text/markdown",
            "text": _rewrite_repo_relative_links(text),
        }


def _rewrite_repo_relative_links(text: str) -> str:
    """Make the repo README render correctly as the PyPI long description.

    pypi.org resolves no repo-relative paths, so every relative Markdown link
    target and HTML ``src``/``href``/``srcset`` value is rewritten: images to raw
    file URLs (so they display), other paths to GitHub blob URLs, and ``#anchor``
    links to the README on GitHub. Absolute URLs and ``mailto:`` links are kept.
    """
    text = _MARKDOWN_TARGET.sub(lambda m: f"]({_absolute(m.group(1))})", text)
    return _HTML_TARGET.sub(lambda m: f'{m.group(1)}="{_absolute(m.group(2))}"', text)


def _absolute(target: str) -> str:
    if _ABSOLUTE.match(target):
        return target
    if target.startswith("#"):
        return f"{_REPO}{target}"
    path = target.removeprefix("./")
    base = _REPO_RAW if _IMAGE.search(path) else _REPO_BLOB
    return f"{base}/{path}"
