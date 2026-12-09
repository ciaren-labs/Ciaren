"""Figures for docs/guide/flow-assistant*.md (written to docs/public/illustrations/guide/assistant-*)."""

from __future__ import annotations

from build import figure
from sketch import (
    GREEN,
    GREEN_SOFT,
    INK,
    INK_SOFT,
    RED,
    VIOLET,
    VIOLET_SOFT,
    Figure,
)

W = 980
LEFT = 44


@figure("guide/assistant-review-loop")
def review_loop() -> Figure:
    fig = Figure(
        "guide/assistant-review-loop",
        W,
        400,
        "The assistant loop. You describe the flow and the assistant drafts and checks a proposal on placeholder "
        "rows. You review it and choose Apply and save, Regenerate, Edit request or Discard. Applying saves a new "
        "flow revision that Undo or Activity can reverse. Running the flow is a separate step you take.",
    )
    fig.heading(LEFT, 56, "Nothing changes until you apply, nothing runs until you run")
    y, w, gap = 120, 190, 50
    xs = [LEFT + i * (w + gap) for i in range(4)]
    cards = [
        ("1. You ask", "Create proposal", "input"),
        ("2. Assistant drafts", "checks on fake rows", "transform"),
        ("3. You review", "Apply and save", "clean"),
        ("4. Revision saved", "Undo, or Activity", "output"),
    ]
    for x, (label, detail, kind) in zip(xs, cards, strict=True):
        fig.node(x, y, label, detail, kind=kind, w=w)
    for a, b in zip(xs, xs[1:], strict=False):
        fig.arrow([(a + w + 6, y + 31), (b - 6, y + 31)], stroke=INK_SOFT)

    # the review loop-back
    fig.arrow([(xs[2] + 60, y + 72), (xs[2] + 60, 232), (xs[1] + 100, 232), (xs[1] + 100, y + 74)], stroke=VIOLET)
    fig.note(xs[1] + 110, 262, ["Regenerate or Edit request:", "the assistant drafts again"], size=22, fill=VIOLET)
    fig.note(xs[2] + 78, 200, "Discard: nothing saved", size=21, fill=RED)

    # run is separate
    fig.node(xs[3], 300, "Run", "you choose it", kind="check", w=w)
    fig.arrow([(xs[3] + 95, y + 72), (xs[3] + 95, 292)], stroke=GREEN, dash="6 5")
    fig.note(xs[3] + 85, 252, ["applying never", "runs the flow"], size=21, fill=GREEN, anchor="end")
    return fig


@figure("guide/assistant-data-boundary")
def data_boundary() -> Figure:
    fig = Figure(
        "guide/assistant-data-boundary",
        W,
        530,
        "What the assistant sends to the model provider and what stays on your Ciaren server. The provider "
        "receives your request text, the node catalog, the canvas as node types and connections with temporary "
        "references, and column types and profile statistics. Files, rows, filenames, dataset IDs, connection "
        "details, node labels, scripts, error text and your API key stay on the server unless you put them in "
        "your request text. Other column names are sent only when you opt in for one request.",
    )
    fig.heading(LEFT, 56, "What the provider sees, and what it never does")

    # server
    fig.box(LEFT, 96, 560, 392, r=16, stroke=GREEN, width=1.5, double=False, dash="7 6")
    fig.text(LEFT + 18, 122, "Your Ciaren server", role="sans", size=14, weight=650, fill=GREEN)
    fig.box(LEFT + 24, 140, 512, 134, r=12, fill=GREEN_SOFT, stroke=INK, width=1.5)
    fig.text(LEFT + 42, 168, "Stays here unless your request names it", role="sans", size=15, weight=650)
    stays = [
        "files, samples and row values",
        "filenames, dataset IDs, connection details",
        "node labels, scripts, full settings",
        "run errors, logs and traces",
    ]
    for i, line in enumerate(stays):
        fig.text(LEFT + 42, 196 + i * 22, line, role="sans", size=13.5, fill=INK_SOFT)
    fig.box(LEFT + 24, 296, 512, 70, r=12, fill=GREEN_SOFT, stroke=INK, width=1.5)
    fig.text(LEFT + 42, 324, "Your API key", role="sans", size=15, weight=650)
    fig.text(LEFT + 42, 348, "OS keychain, env var or secret file", role="sans", size=13.5, fill=INK_SOFT)
    fig.box(LEFT + 24, 388, 512, 78, r=12, stroke=INK_SOFT, width=1.4, double=False, dash="5 5")
    fig.text(LEFT + 42, 416, "Column names: opt-in per request", role="sans", size=15, weight=650, fill=INK_SOFT)
    fig.text(LEFT + 42, 440, "Include column names in this request", role="mono", size=12.5, fill=INK_SOFT)

    # provider
    px = 660
    fig.box(px, 96, 276, 392, r=16, stroke=VIOLET, width=1.5, double=False, dash="7 6")
    fig.text(px + 18, 122, "Model provider", role="sans", size=14, weight=650, fill=VIOLET)
    fig.box(px + 20, 140, 236, 326, r=12, fill=VIOLET_SOFT, stroke=INK, width=1.5)
    fig.text(px + 36, 168, "Receives", role="sans", size=15, weight=650)
    gets = [
        "your request text",
        "node catalog",
        "canvas as node types",
        "  and connections (n0, d0)",
        "column refs (c0), coarse",
        "  types, null and distinct",
        "  counts from the profile",
        "check results as types",
    ]
    for i, line in enumerate(gets):
        fig.text(px + 36, 198 + i * 24, line, role="sans", size=13.5, fill=INK_SOFT)

    fig.arrow([(LEFT + 566, 300), (px - 8, 300)], stroke=INK)
    fig.note(LEFT + 570, 280, "request", size=21, fill=INK)
    fig.arrow([(px - 8, 340), (LEFT + 566, 340)], stroke=INK_SOFT)
    fig.note(LEFT + 570, 372, "reply", size=21, fill=INK_SOFT)
    fig.note(LEFT, 512, "Credentials or row values you type into the request are sent.", size=20, fill=RED)
    return fig
