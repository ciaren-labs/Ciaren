"""Figures for docs/guide/ (setup, connections, webhooks).

Figure names start with ``guide/``; ``guide/assistant-`` belongs to the assistant pages.
"""

from __future__ import annotations

from build import figure
from sketch import (
    GREEN,
    INK,
    INK_SOFT,
    RED,
    VIOLET,
    Figure,
)

W = 980


def _region(fig: Figure, x: float, y: float, w: float, h: float, label: str, *, color: str = INK_SOFT) -> None:
    """A large dashed area with a label; contents are drawn separately."""
    fig.box(x, y, w, h, r=16, stroke=color, width=1.5, double=False, dash="7 6")
    fig.text(x + 18, y + 26, label, role="sans", size=14, weight=650, fill=color)


def _chain(fig: Figure, y: float, x: float, specs: list[tuple[str, str, str]], gap: float = 46) -> float:
    """Draw nodes left to right joined by arrows; return the right edge of the last one."""
    prev_right = None
    for label, detail, kind in specs:
        if prev_right is not None:
            x = prev_right + gap
            fig.arrow([(prev_right + 6, y + 31), (x - 8, y + 31)], stroke=INK_SOFT)
        _, _, w, _ = fig.node(x, y, label, detail, kind=kind)
        prev_right = x + w
    return prev_right or x


@figure("guide/architecture")
def architecture() -> Figure:
    fig = Figure(
        "guide/architecture",
        W,
        420,
        "The browser talks to one ciaren serve process on port 8055. That process serves the editor files and "
        "the REST API, runs flows in the engine, and runs the scheduler. It stores metadata in the database, "
        "files in the data directory, and reads from your own databases and storage through connections.",
    )
    fig.heading(44, 56, "one process, one port, two places to store things")

    fig.node(44, 190, "Browser", "visual editor", kind="input", w=170)
    fig.note(44, 170, "localhost:8055", size=22)
    fig.arrow([(222, 221), (300, 221)], stroke=INK_SOFT)

    _region(fig, 308, 84, 352, 304, "ciaren serve")
    inner = [
        ("Editor files", "the built web app", "output"),
        ("REST API", "/api/*", "transform"),
        ("Engine", "polars or pandas", "transform"),
        ("Scheduler", "cron, in the same process", "clean"),
    ]
    for i, (label, detail, kind) in enumerate(inner):
        fig.node(332, 112 + i * 68, label, detail, kind=kind, w=304)

    targets = [
        (96, "Metadata database", "flows · runs · schedules", "input"),
        (202, "Data directory", ".data: uploads · outputs", "input"),
        (308, "Your own sources", "SQL · storage · REST", "clean"),
    ]
    for y, label, detail, kind in targets:
        fig.node(724, y, label, detail, kind=kind, w=232)
        fig.arrow([(666, 236), (700, y + 31), (716, y + 31)], stroke=INK_SOFT)
    fig.note(724, 188, "SQLite file by default", size=21)
    fig.note(724, 294, "kept out of the database", size=21)
    fig.note(724, 400, "through Connections", size=21)
    return fig


@figure("guide/secret-resolution")
def secret_resolution() -> Figure:
    fig = Figure(
        "guide/secret-resolution",
        W,
        410,
        "A saved connection holds only a secret reference. When the connection is used, Ciaren resolves the "
        "reference from an environment variable, the OS keychain, or a secret file, and hands the value to "
        "the database driver in memory. The value is never stored, returned by the API, or exported.",
    )
    fig.heading(44, 56, "the connection stores a reference, never the value")

    fig.node(44, 170, "Connection", "secret: keyring:pg-main", kind="input")
    sources = [
        (90, "Environment variable", "PG_PASSWORD or env:PG_PASSWORD"),
        (170, "OS keychain", "keyring:pg-main"),
        (250, "Secret file", "file:/run/secrets/pg_password"),
    ]
    for y, label, detail in sources:
        fig.node(380, y, label, detail, kind="clean", w=300)
        fig.arrow([(262, 201), (320, y + 31), (372, y + 31)], stroke=INK_SOFT)
        fig.arrow([(688, y + 31), (724, 201)], stroke=INK_SOFT)
    fig.node(730, 170, "Driver", "value held in memory", kind="output", w=220)

    fig.note(44, 270, ["saved in the database:", "the reference only"], size=22)
    fig.note(380, 346, "env: refuses CIAREN_* variables · file: stays in allowed folders", size=21, fill=RED)
    fig.note(
        44, 376, "never written to the database, returned by the API, or put in exported Python", size=23, fill=GREEN
    )
    return fig


@figure("guide/webhook-flow")
def webhook_flow() -> Figure:
    fig = Figure(
        "guide/webhook-flow",
        W,
        420,
        "Inbound: a caller posts to the trigger endpoint with the secret header, Ciaren checks the secret and "
        "any idempotency key, runs the flow, and returns the run. Outbound: when a run fails or a schedule "
        "disables itself, Ciaren posts a JSON alert to the configured notification URL.",
    )
    fig.heading(44, 56, "two webhooks, opposite directions")

    fig.note(44, 108, "inbound: CIAREN_WEBHOOK_SECRET", size=24, fill=VIOLET)
    right = _chain(
        fig,
        122,
        44,
        [
            ("Caller", "CI job · Airflow · curl", "input"),
            ("Check secret", "404 unset · 403 wrong", "check"),
            ("Idempotency-Key", "seen: return first run", "clean"),
            ("Run the flow", "blocks until done", "transform"),
        ],
        gap=36,
    )
    fig.note(
        44, 232, "the response is the run: status success or failed, with error_message on failure", size=22, fill=INK
    )
    assert right <= W - 10

    fig.note(44, 300, "outbound: CIAREN_NOTIFY_WEBHOOK_URL", size=24, fill=RED)
    right = _chain(
        fig,
        314,
        44,
        [
            ("Run fails", "or a schedule auto-disables", "check"),
            ("JSON POST", "run_failed · schedule_auto_disabled", "transform"),
            ("Your receiver", "chat bridge · ntfy", "output"),
        ],
        gap=40,
    )
    assert right <= W - 10
    fig.note(44, 394, "5 second timeout, no retries, X-Ciaren-Secret header when a secret is set", size=21, fill=INK_SOFT)
    return fig

