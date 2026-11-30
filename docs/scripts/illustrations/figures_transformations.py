"""Figures for docs/transformations/.

Every value drawn here comes from the node's own behavior on the sample rows
shown; keep a figure and its page in sync.
"""

from __future__ import annotations

from build import figure
from sketch import GREEN, GREEN_SOFT, INK_SOFT, MARKER, RED, VIOLET, BLUE_SOFT, Figure


@figure("transformations/join-types")
def join_types() -> Figure:
    fig = Figure(
        "transformations/join-types",
        980,
        600,
        "Join types on two small tables keyed by id. Inner keeps ids 1 and 2. Left adds id 3 with a "
        "null plan. Outer also adds id 4 with a null name. Semi keeps the matching left rows, ids 1 "
        "and 2. Anti keeps the non-matching left row, id 3.",
    )
    left_cols, left_rows = ["id", "name"], [[1, "Ada"], [2, "Lin"], [3, "Sam"]]
    right_cols, right_rows = ["id", "plan"], [[1, "pro"], [2, "free"], [4, "team"]]

    fig.heading(44, 52, "Same inputs, different how")
    fig.note(44, 96, "left input", size=22, fill=VIOLET)
    fig.table(44, 108, left_cols, left_rows, row_styles={2: {"fill": MARKER}})
    fig.note(250, 96, "right input", size=22, fill=VIOLET)
    fig.table(250, 108, right_cols, right_rows, row_styles={2: {"fill": MARKER}})
    fig.note(470, 160, ["on: id", "id 3 only on the left,", "id 4 only on the right"], size=22, fill=INK_SOFT)

    full_cols = ["id", "name", "plan"]
    results = [
        (44, 270, "inner", full_cols, [[1, "Ada", "pro"], [2, "Lin", "free"]], {}),
        (
            340,
            270,
            "left",
            full_cols,
            [[1, "Ada", "pro"], [2, "Lin", "free"], [3, "Sam", "null"]],
            {2: {"fill": MARKER}},
        ),
        (
            640,
            270,
            "outer",
            full_cols,
            [[1, "Ada", "pro"], [2, "Lin", "free"], [3, "Sam", "null"], [4, "null", "team"]],
            {2: {"fill": MARKER}, 3: {"fill": MARKER}},
        ),
        (44, 450, "semi", left_cols, [[1, "Ada"], [2, "Lin"]], {}),
        (340, 450, "anti", left_cols, [[3, "Sam"]], {0: {"fill": MARKER}}),
    ]
    for x, y, label, cols, rows, styles in results:
        fig.note(x, y - 12, f"how: {label}", size=24, fill=GREEN if label != "anti" else RED)
        fig.table(x, y, cols, rows, row_styles=styles or None)
    fig.note(
        640,
        470,
        ["semi and anti return only", "the left columns, and never", "repeat a left row"],
        size=22,
        fill=INK_SOFT,
    )
    return fig


@figure("transformations/cross-validate-folds")
def cross_validate_folds() -> Figure:
    fig = Figure(
        "transformations/cross-validate-folds",
        980,
        330,
        "K-Fold with n_splits 3 on nine rows. Each round holds out a different block of three rows "
        "for testing and trains on the other six, so every row is tested exactly once.",
    )
    fig.heading(44, 52, "cv_strategy: kfold, n_splits: 3")
    cell, gap, x0 = 52, 6, 150
    for fold in range(3):
        y = 100 + fold * 70
        fig.note(44, y + 33, f"round {fold + 1}", size=24, fill=VIOLET)
        for i in range(9):
            held_out = i // 3 == fold
            x = x0 + i * (cell + gap)
            fig.box(
                x,
                y,
                cell,
                44,
                r=6,
                fill=GREEN_SOFT if held_out else BLUE_SOFT,
                stroke=GREEN if held_out else INK_SOFT,
                double=False,
            )
            fig.text(x + cell / 2, y + 28, str(i + 1), role="mono", size=14, anchor="middle")
    fig.note(x0 + 9 * (cell + gap) + 10, 150, ["green: tested", "blue: trained"], size=22, fill=INK_SOFT)
    return fig
