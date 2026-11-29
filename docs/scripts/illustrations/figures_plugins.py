"""Figures for docs/plugins/ and docs/api/.

Every step drawn here follows the code: app/plugins/install.py and loader.py for
the plugin lifecycle, app/plugin_api/node_runtime.py for the node contract, and
app/core/auth.py plus app/core/csrf.py for the API request checks.
"""

from __future__ import annotations

from build import figure
from sketch import (
    AMBER,
    AMBER_SOFT,
    BLUE,
    BLUE_SOFT,
    GREEN,
    GREEN_SOFT,
    INK_SOFT,
    RED,
    VIOLET,
    VIOLET_SOFT,
    Figure,
)


def card(
    fig: Figure,
    x: float,
    y: float,
    w: float,
    h: float,
    title: str,
    lines: list[str],
    *,
    stroke: str = INK_SOFT,
    fill: str | None = None,
    mono: bool = False,
) -> None:
    """A labeled box: bold title, then one short line per entry."""
    fig._open(f"card {title}@{x:.0f},{y:.0f}", x, y, x + w, y + h)
    fig.box(x, y, w, h, r=12, fill=fill, stroke=stroke)
    fig.text(x + 14, y + 28, title, size=15.5, weight=650)
    for i, line in enumerate(lines):
        fig.text(x + 14, y + 52 + i * 20, line, role="mono" if mono else "sans", size=12.5, fill=INK_SOFT)
    fig._owner = None


@figure("plugins/lifecycle")
def lifecycle() -> Figure:
    fig = Figure(
        "plugins/lifecycle",
        1000,
        400,
        "How a plugin goes from a .ciarenplugin package to nodes in the editor: install verifies "
        "the signature and digest, you approve it, the loader checks the install tree, version "
        "compatibility and permissions before importing the code, and then the plugin registers "
        "its nodes and connectors.",
    )
    fig.heading(36, 52, "from package to palette")

    w, h, gap, top = 164, 128, 33, 96
    steps = [
        ("1  Install", ["verify signature", "and package digest", "extract to ~/.ciaren/plugins"], BLUE, BLUE_SOFT),
        ("2  Approve", ["you grant the code", "permission to run", "(Plugins page)"], AMBER, AMBER_SOFT),
        ("3  Load", ["install tree unchanged?", "Ciaren + API version", "compatible?"], VIOLET, VIOLET_SOFT),
        ("4  Import", ["run the entry point,", "call Plugin.register()", "on the registry"], VIOLET, VIOLET_SOFT),
        ("5  Use", ["nodes and connectors", "join the catalog,", "palette and exports"], GREEN, GREEN_SOFT),
    ]
    xs = []
    for i, (title, lines, stroke, soft) in enumerate(steps):
        x = 36 + i * (w + gap)
        xs.append(x)
        card(fig, x, top, w, h, title, lines, stroke=stroke, fill=soft)
        if i:
            fig.arrow([(x - gap + 4, top + h / 2), (x - 5, top + h / 2)], stroke=INK_SOFT)

    notes = [
        (xs[0], "invalid signature:", "install is refused", RED),
        (xs[1], "not approved:", "code is never imported", RED),
        (xs[2], "files changed or", "incompatible: not loaded", RED),
        (xs[3], "an error here is", "isolated to this plugin", RED),
    ]
    for x, a, b, color in notes:
        fig.note(x + 4, top + h + 38, [a, b], size=21, fill=color)

    fig.text(
        36,
        top + h + 128,
        "Entry-point packages (pip install) skip steps 1 and 2: pip installed them on purpose.",
        size=14,
        fill=INK_SOFT,
    )
    fig.text(
        36,
        top + h + 150,
        "Details: /api/plugins/diagnostics lists loaded plugins, gated plugins and load errors.",
        size=14,
        fill=INK_SOFT,
    )
    return fig


@figure("plugins/node-in-engine")
def node_in_engine() -> Figure:
    fig = Figure(
        "plugins/node-in-engine",
        1000,
        470,
        "A plugin node has three jobs. Its NodeSpec feeds the catalog, so the palette and sidebar "
        "form appear. Its NodeRuntime runs on a pandas frame that Ciaren converts from and to the "
        "active engine. Its to_python_code method adds the node to the exported scripts.",
    )
    fig.heading(36, 52, "what each part of a plugin node does")

    # lane 1: describe
    fig.note(36, 106, "describe", size=26, fill=VIOLET)
    card(fig, 36, 120, 250, 86, "NodeProvider.nodes()", ["returns the NodeSpec"], stroke=VIOLET, fill=VIOLET_SOFT)
    card(fig, 372, 120, 250, 86, "Node catalog", ["GET /api/catalog/nodes"], stroke=INK_SOFT)
    card(fig, 708, 120, 256, 86, "Editor", ["palette entry, config form"], stroke=INK_SOFT)
    fig.arrow([(290, 163), (366, 163)], stroke=INK_SOFT)
    fig.arrow([(626, 163), (702, 163)], stroke=INK_SOFT)

    # lane 2: run
    fig.note(36, 262, "run", size=26, fill=GREEN)
    card(fig, 36, 276, 250, 86, "Engine frame", ["polars or pandas"], stroke=INK_SOFT)
    card(
        fig,
        372,
        276,
        250,
        86,
        "NodeRuntime.execute()",
        ["inputs and result are pandas"],
        stroke=GREEN,
        fill=GREEN_SOFT,
    )
    card(fig, 708, 276, 256, 86, "Next node", ["gets the engine frame back"], stroke=INK_SOFT)
    fig.arrow([(290, 319), (366, 319)], stroke=INK_SOFT)
    fig.arrow([(626, 319), (702, 319)], stroke=INK_SOFT)
    fig.note(296, 306, "to pandas", size=19, fill=INK_SOFT)
    fig.note(632, 306, "to engine", size=19, fill=INK_SOFT)

    # lane 3: export
    fig.note(36, 410, "export", size=26, fill=AMBER)
    fig.text(
        150,
        410,
        "to_python_code() adds the node's lines to the pandas and polars scripts.",
        size=14,
        fill=INK_SOFT,
    )
    fig.text(
        150,
        434,
        "Without it the node still runs, but Export Python cannot include it.",
        size=14,
        fill=INK_SOFT,
    )
    return fig


@figure("api/request-checks")
def request_checks() -> Figure:
    fig = Figure(
        "api/request-checks",
        1000,
        400,
        "Checks a request to /api goes through. Health, docs, the static UI, the webhook trigger "
        "and CORS preflights skip the token check. With CIAREN_API_TOKEN set, a request needs the "
        "token or gets 401. Without a token, a browser request with an untrusted Origin that "
        "changes data gets 403. Then the route runs.",
    )
    fig.heading(36, 52, "what happens to an /api request")

    top, h = 104, 112
    cards = [
        (36, 200, "Client", ["curl, SDK, the editor,", "a CI job"], INK_SOFT, None),
        (292, 200, "1  API token", ["only when CIAREN_API_TOKEN", "is set: Bearer or", "X-Ciaren-Token"], BLUE, BLUE_SOFT),
        (548, 200, "2  Origin guard", ["only without a token:", "POST, PUT, PATCH, DELETE", "with a browser Origin"], AMBER, AMBER_SOFT),
        (804, 160, "Route", ["validates the body,", "runs the service"], GREEN, GREEN_SOFT),
    ]
    for x, w, title, lines, stroke, soft in cards:
        card(fig, x, top, w, h, title, lines, stroke=stroke, fill=soft)
    for x0, x1 in ((240, 286), (496, 542), (752, 798)):
        fig.arrow([(x0, top + h / 2), (x1, top + h / 2)], stroke=INK_SOFT)

    fig.note(292, top + h + 40, ["wrong or missing token:", "401"], size=22, fill=RED)
    fig.note(548, top + h + 40, ["Origin not local, not in", "CORS_ORIGINS or TRUSTED_HOSTS: 403"], size=22, fill=RED)

    fig.text(36, 316, "Skip the token check: /health, /ready, /docs, /redoc, /openapi.json, the web UI files,", size=14, fill=INK_SOFT)
    fig.text(36, 338, "CORS preflights, POST /api/flows/{id}/trigger (it needs X-Ciaren-Secret) and GET /api/settings/webhook.", size=14, fill=INK_SOFT)
    fig.text(36, 360, "A request without an Origin header (curl, scripts) never meets the origin guard.", size=14, fill=INK_SOFT)
    return fig
