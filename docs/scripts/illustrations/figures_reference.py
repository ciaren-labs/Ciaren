"""Figures for docs/guide/ concept pages (engines, parameters, machine learning)."""

from __future__ import annotations

from build import figure
from sketch import (
    AMBER_SOFT,
    BLUE_SOFT,
    GREEN,
    GREEN_SOFT,
    INK,
    INK_SOFT,
    VIOLET,
    VIOLET_SOFT,
    Figure,
)

W = 980


def _card(
    fig: Figure,
    x: float,
    y: float,
    w: float,
    h: float,
    title: str,
    lines: list[str],
    *,
    fill: str,
    mono: bool = False,
) -> None:
    """A rounded card with a bold title and up to three detail lines."""
    fig.box(x, y, w, h, fill=fill)
    fig.text(x + 18, y + 30, title, size=16, weight=650)
    for i, line in enumerate(lines):
        fig.text(x + 18, y + 54 + i * 20, line, role="mono" if mono else "sans", size=13, fill=INK_SOFT)


@figure("concepts/engine-choice")
def engine_choice() -> Figure:
    fig = Figure(
        "concepts/engine-choice",
        W,
        400,
        "How a run picks its engine. It uses the engine sent with the run if there is one. "
        "Otherwise it uses the engine saved with the flow. Otherwise it uses the server default, "
        "polars. The run records the engine it used.",
    )
    fig.heading(44, 56, "a run takes the first engine that is set")
    w, h, gap, y = 250, 92, 65, 100
    xs = [44 + i * (w + gap) for i in range(3)]
    cards = [
        ("1. Sent with the run", ["editor toolbar", "or the API request body"], BLUE_SOFT),
        ("2. Saved with the flow", ["picked in the editor,", "stored when you save"], AMBER_SOFT),
        ("3. Server default", ["polars, or the value of", "CIAREN_DEFAULT_ENGINE"], VIOLET_SOFT),
    ]
    for x, (title, lines, fill) in zip(xs, cards, strict=True):
        _card(fig, x, y, w, h, title, lines, fill=fill)
    for i in range(2):
        x0 = xs[i] + w + 8
        fig.arrow([(x0, y + h / 2), (x0 + gap - 16, y + h / 2)], stroke=INK_SOFT)
        fig.note(x0 + 2, y + h / 2 - 12, "if none", size=20)
    ry = 270
    rw = 420
    rx = (W - rw) / 2
    fig.box(rx, ry, rw, 70, fill=GREEN_SOFT, stroke=GREEN)
    fig.text(rx + rw / 2, ry + 31, "The run uses that engine", size=16, weight=650, anchor="middle")
    fig.text(rx + rw / 2, ry + 53, "and records it on the run", size=13, fill=INK_SOFT, anchor="middle")
    for x in xs:
        fig.arrow([(x + w / 2, y + h + 8), (rx + rw / 2 + (x - 44 - 330) * 0.45, ry - 10)], stroke=INK_SOFT)
    fig.note(44, 380, "Preview always runs on pandas, whatever the toolbar shows.", size=21)
    return fig


@figure("concepts/parameters-resolution")
def parameters_resolution() -> Figure:
    fig = Figure(
        "concepts/parameters-resolution",
        W,
        470,
        "How a parameter reaches a node. On a run, a schedule or an API call, Ciaren picks the value "
        "from the run override, then the schedule override, then the declared default, and substitutes "
        "it into the node field as a typed value. On export, Ciaren uses the declared default and writes "
        "it as a variable at the top of the script, which the code then uses.",
    )
    fig.heading(44, 56, "same {{ keep }}, resolved two ways")

    def row(y: float, label: str) -> None:
        fig.note(44, y - 14, label, size=22)
        fig.node(44, y, "Limit Rows", "rows: {{ keep }}", kind="clean", w=230)

    # Run
    y = 130
    row(y, "run, schedule or API call")
    fig.arrow([(288, y + 31), (352, y + 31)], stroke=INK_SOFT)
    _card(
        fig, 360, y - 10, 310, 84, "Pick the value", ["run override, else schedule", "override, else default"], fill=VIOLET_SOFT
    )
    fig.arrow([(684, y + 31), (748, y + 31)], stroke=INK_SOFT)
    fig.node(756, y, "Limit Rows", "rows: 250", kind="clean", w=180)
    fig.note(756, y + 92, "typed: an integer, not text", size=20, fill=GREEN)

    # Export
    y = 320
    row(y, "export to Python")
    fig.arrow([(288, y + 31), (352, y + 31)], stroke=INK_SOFT)
    _card(fig, 360, y - 10, 310, 84, "Use the default", ["no run values exist", "when you export"], fill=VIOLET_SOFT)
    fig.arrow([(684, y + 31), (748, y + 31)], stroke=INK_SOFT)
    fig.box(756, y - 10, 180, 84, fill=BLUE_SOFT)
    fig.text(770, y + 24, "keep = 100", role="mono", size=14, fill=INK)
    fig.text(770, y + 50, "df.head(keep)", role="mono", size=14, fill=INK)
    fig.note(756, y + 102, "a variable you can edit", size=20, fill=VIOLET)
    return fig


@figure("concepts/ml-model-wire")
def ml_model_wire() -> Figure:
    fig = Figure(
        "concepts/ml-model-wire",
        W,
        440,
        "How data and the model move through a training flow. Train / Test Split sends its train output "
        "to Train Classifier and its test output to Predict. Train Classifier saves the fitted model to "
        "MLflow and sends only a model reference to Predict over the model wire. Predict sends its "
        "predictions to Evaluate.",
    )
    fig.heading(44, 56, "the model wire carries a reference, not the model")
    fig.node(44, 200, "Train / Test Split", "seed + stratify", kind="ml", w=200)
    fig.node(380, 100, "Train Classifier", "preprocessing + model", kind="ml", w=230)
    fig.node(380, 300, "Predict", "test rows + model", kind="ml", w=230)
    fig.node(730, 300, "Evaluate", "accuracy, F1, AUC", kind="ml", w=200)

    _card(fig, 730, 94, 206, 74, "MLflow", ["fitted model + steps", "saved with the run"], fill=AMBER_SOFT)

    fig.arrow([(250, 222), (310, 150), (372, 134)], stroke=INK_SOFT)
    fig.note(256, 178, "train", size=21)
    fig.arrow([(250, 246), (310, 322), (372, 334)], stroke=INK_SOFT)
    fig.note(256, 322, "test", size=21)
    fig.step(618, 722, 134, "saves")
    fig.step(618, 722, 334, "predictions")

    fig.arrow([(495, 172), (495, 292)], stroke=VIOLET, width=2.8, dash="7 6")
    fig.note(512, 222, "model reference", size=22, fill=VIOLET)
    fig.note(512, 246, "URI, task, target, features", size=19, fill=INK_SOFT)
    fig.note(44, 410, "Predict loads the model from MLflow itself, so the flow stays small and reproducible.", size=21)
    return fig
