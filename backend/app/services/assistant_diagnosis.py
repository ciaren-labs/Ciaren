# SPDX-License-Identifier: AGPL-3.0-only
"""Explain the latest failed run on the server.

The stored error text, logs and row values are read here only. They are matched against
fixed kinds, and the reply shows the user the failing node, the missing column and the
closest existing one by name. The provider receives ``Diagnosis.payload``: codes, the node's
index on the canvas, its type and, for a missing column, the index of the suggested column
in a schema the planner already received.
"""

import difflib
import re
import unicodedata
from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.dataset import Dataset
from app.db.models.dataset_version import DatasetVersion
from app.db.models.run import FlowRun
from app.engine.node_metadata import BUILTIN_NODE_META
from app.schemas.assistant import DiagnosisKind, Suggestion
from app.services.assistant_graph import INPUTS, Graph
from app.services.assistant_nodes import MODELS, column_fields

#: Kind -> (check group, what happened, generic next step). The group selects the
#: structure-route check; every text is fixed, so none of it repeats stored error text.
KINDS: dict[DiagnosisKind, tuple[str, str, str]] = {
    "missing_column": (
        "schema",
        "A column the step reads is missing from its input.",
        "Open the node and choose a column that exists in its input.",
    ),
    "type_cast": (
        "schema",
        "A value could not be converted to the type the step needs.",
        "Compare the column types in the input preview with the step's settings, or add Change Type before it.",
    ),
    "date_parse": (
        "schema",
        "A date or time value did not match the expected format.",
        "Check the date format in the step settings against the values in the input preview.",
    ),
    "join_key_type": (
        "schema",
        "The join keys have different types on each side.",
        "Add Change Type before the Join so both keys share one type.",
    ),
    "arithmetic": (
        "schema",
        "A calculation divided by zero or met a missing value.",
        "Fill or drop missing values before this step, or guard the divisor in its expression.",
    ),
    "empty_input": (
        "input",
        "The step received no rows or no columns.",
        "Check the input file and the filters before this step in the preview.",
    ),
    "input_unavailable": (
        "input",
        "An input dataset or its version is unavailable.",
        "Restore or re-enable the dataset, or pin the input to a version that exists.",
    ),
    "connection": (
        "input",
        "A connection failed, or its credentials or permissions were refused.",
        "Test the connection on the Connections page and check its credentials.",
    ),
    "timeout": (
        "configuration",
        "The run exceeded its time limit or stopped before it finished.",
        "Run the flow again, or reduce the input with Limit Rows before the slow step.",
    ),
    "python_transform": (
        "configuration",
        "The Python transform raised an error.",
        "Open the Python transform and test its code against the input preview.",
    ),
    "invalid_config": (
        "configuration",
        "A step is missing a required setting.",
        "Open the node and fill in its required fields.",
    ),
    "unknown": (
        "configuration",
        "The run failed with an error the assistant does not classify.",
        "Open the failing node and compare its settings with its input preview.",
    ),
}

# Matched locally against the lowercased stored error, in order, when the run's node
# results do not decide the kind. Each entry covers the pandas and the Polars wording.
_WORDING: tuple[tuple[DiagnosisKind, str], ...] = (
    ("timeout", r"time limit|timed out|timeout|interrupted before it finished|stopped by server shutdown"),
    (
        "input_unavailable",
        r"dataset version .* not found|dataset '.*' (was deleted|is disabled)|no such file|file not found",
    ),
    (
        "connection",
        r"connection|could not connect|credential|permission denied|access denied|authenticat|unauthori[sz]ed"
        r"|forbidden|password",
    ),
    (
        "missing_column",
        r"unable to find column|columnnotfound|not in index|keyerror|column .*not found|no column named"
        r"|are in the \[columns\]|^''$",
    ),
    (
        "date_parse",
        r"time data|(does not|doesn't) match format|unconverted data|strptime|could not parse|outofboundsdatetime"
        r"|conversion from `str` to `(date|datetime)",
    ),
    (
        "arithmetic",
        r"division by zero|divide by zero|zerodivision|float nan to integer|boolean value of na|natype"
        r"|non-finite values",
    ),
    (
        "type_cast",
        r"could not convert|invalid literal|cannot cast|conversion from|casting|unsupported operand type"
        r"|invalidoperation|dtype|not supported between instances",
    ),
    ("empty_input", r"no columns to parse|empty data|is empty|zero rows"),
    ("invalid_config", r"requires|is required|missing required"),
)
_PATTERNS = tuple((kind, re.compile(pattern)) for kind, pattern in _WORDING)
_MISSING = next(p for kind, p in _PATTERNS if kind == "missing_column")
# Quoted literals in an error are often row values; they are removed before matching.
# Backticks stay: Polars writes type names in them.
_LITERALS = re.compile(r"([\"'])[^\"'\n]*\1")
_JOIN_TYPES = re.compile(r"merge on .* columns|datatypes of join keys|join keys|dtype|does not match")
# Overlapping, so "['b']" inside a quoted pandas message still yields b.
_QUOTED = re.compile(r"(?=([\"'`])([^\"'`\n]{1,255})\1)")
_TYPE_LABELS = {m.type: m.label for m in BUILTIN_NODE_META}
#: Names shown to the user are capped like the planner's schema names.
NAME = 96
SHOWN_COLUMNS = 24
#: Ends the Build request a fix suggestion sends; the server serves that request itself.
FIX_TAIL = "Change no other node."


def type_label(node_type: str) -> str:
    return _TYPE_LABELS.get(node_type, "Plugin node")


def visible(name: str) -> str:
    """``name`` without control, format, private-use or surrogate characters, such as
    invisible Unicode tags, capped to the length the card shows."""
    return "".join(c for c in name if unicodedata.category(c) not in ("Cc", "Cf", "Co", "Cs"))[:NAME]


def _config(node: Graph) -> Graph:
    data = node.get("data")
    config = data.get("config") if isinstance(data, dict) else None
    return config if isinstance(config, dict) else {}


def _label(node: Graph) -> str | None:
    data = node.get("data")
    label = data.get("label") if isinstance(data, dict) else None
    return label if isinstance(label, str) and label else None


@dataclass
class Diagnosis:
    kind: DiagnosisKind
    node_id: str | None = None
    node_type: str | None = None
    label: str | None = None
    #: Index of the failing node in the current canvas, the ref the provider sees.
    node_index: int | None = None
    missing: str | None = None
    columns: list[str] = field(default_factory=list)
    closest: str | None = None
    #: A step added after the generic one, e.g. a version to update to.
    alternative: str | None = None
    #: The label and both column names are shown exactly, so a request may quote them.
    exact: bool = False

    @property
    def group(self) -> str:
        return KINDS[self.kind][0]

    @property
    def summary(self) -> str:
        """The fixed sentence for this kind, without names."""
        return KINDS[self.kind][1]

    def next_step(self) -> str:
        if self.kind == "missing_column" and self.missing and self.closest and self.node_type:
            step = f"Change the {type_label(self.node_type)} column from {self.missing} to {self.closest}."
        else:
            step = KINDS[self.kind][2]
        return " ".join(filter(None, [step, self.alternative]))

    def what_happened(self) -> str:
        if self.kind == "missing_column" and self.missing:
            return f"The column {self.missing} is not in the input of this step."
        return self.summary

    def explain(self, advice: str | None = None) -> Graph:
        """Reply fields for a turn that proposes nothing: the text, the card and the fix."""
        fix = self.fix()
        manual = "" if fix else " This canvas requires a manual edit."
        return {
            "message": self.message(advice) + manual,
            "diagnosis": self.reply(advice),
            **({"suggestions": [fix.model_dump(exclude_none=True)]} if fix else {}),
        }

    def payload(self, shared: dict[str, int] | None = None, names: bool = False) -> Graph:
        """The facts the provider may see. ``shared`` maps the names of a schema the
        provider already received to their indexes there."""
        known = self.node_type in _TYPE_LABELS
        facts: Graph = {
            "category": self.group,
            "kind": self.kind,
            "node": self.node_index,
            "node_type": (self.node_type if known else "plugin") if self.node_type else None,
        }
        if self.kind == "missing_column":
            facts["suggested_column"] = (shared or {}).get(self.closest) if self.closest else None
            if names and self.missing:
                facts["missing_column_name"] = self.missing[:NAME]
        return facts

    def message(self, advice: str | None = None) -> str:
        """The whole explanation as one text, for replies read without the card."""
        failed = f"{self.label or type_label(self.node_type)} failed." if self.node_type else ""
        return " ".join(filter(None, [failed, self.what_happened(), self.next_step(), advice]))

    def reply(self, advice: str | None = None) -> Graph:
        """What the user sees, with real names. Never includes the stored error text.

        ``advice`` is the fixed check text the provider selected, if any."""
        shown: Graph = {
            "kind": self.kind,
            "summary": self.what_happened(),
            "next_step": self.next_step(),
            "advice": advice,
        }
        if self.node_type:
            shown["node_type"] = type_label(self.node_type)
            shown["node_label"] = self.label or type_label(self.node_type)
        if self.node_index is not None:
            shown["node_id"] = self.node_id
        if self.kind == "missing_column":
            shown.update(
                missing_column=self.missing,
                columns=self.columns[:SHOWN_COLUMNS],
                closest_column=self.closest,
            )
        return {k: v for k, v in shown.items() if v not in (None, [])}

    def fix(self) -> Suggestion | None:
        """A Build request that changes only the failing node's column."""
        if not (
            self.exact
            and self.kind == "missing_column"
            and self.missing
            and self.closest
            and self.node_index is not None
        ):
            return None
        kind = type_label(self.node_type or "")
        return Suggestion(
            label=f"Use {self.closest}",
            action="build_request",
            target=(
                f'In the {kind} node "{self.label or kind}", change the column {self.missing} to {self.closest}. '
                f"{FIX_TAIL}"
            ),
        )

    def column_fix(self, node: Graph) -> Graph | None:
        """The failing node's settings with the missing column changed to the closest one,
        in its column fields only; None when no column field holds it (an expression does)."""
        if self.fix() is None or node.get("type") not in MODELS:
            return None
        old, new = self.missing, self.closest
        cfg = _config(node)
        changes: Graph = {}
        for name, shape in column_fields(node["type"]).items():
            value = cfg.get(name)
            if shape == "column_keys" and isinstance(value, dict) and old in value:
                changes[name] = {(new if k == old else k): v for k, v in value.items()}
            elif isinstance(value, list) and old in value:
                changes[name] = [new if v == old else v for v in value]
            elif value == old:
                changes[name] = new
        return changes or None


def _config_columns(node: Graph) -> list[str]:
    """Column names the node's settings reference, per its column fields."""
    cfg = _config(node)
    found: list[str] = []
    for name, shape in (column_fields(node["type"]) if node.get("type") in MODELS else {}).items():
        value = cfg.get(name)
        if shape == "column_keys" and isinstance(value, dict):
            found += [k for k in value if isinstance(k, str)]
        elif isinstance(value, list):
            found += [v for v in value if isinstance(v, str)]
        elif isinstance(value, str) and value:
            found.append(value)
    return found


def _missing(raw: str, node: Graph, columns: list[str]) -> str | None:
    """A configured column the input lacks. A name quoted in the error counts only when
    the node's own settings contain it, so the reply never repeats arbitrary error text."""
    configured = [c for c in _config_columns(node) if c not in columns]
    quoted: list[str] = [q for _, q in _QUOTED.findall(raw) if q not in columns]
    for name in quoted:
        if name in configured:
            return name
    if configured:
        return configured[0]
    # Expressions name columns inside free text: accept a quoted name only as a whole word there.
    texts = _strings(_config(node))
    return next((q for q in quoted if any(re.search(rf"(?<!\w){re.escape(q)}(?!\w)", t) for t in texts)), None)


def _strings(value: object) -> list[str]:
    if isinstance(value, str):
        return [value]
    if isinstance(value, dict):
        return [s for v in value.values() for s in _strings(v)]
    if isinstance(value, list):
        return [s for v in value for s in _strings(v)]
    return []


def closest(name: str, columns: list[str]) -> str | None:
    """The existing column most like ``name``, by name only."""
    for c in columns:
        if c.casefold() == name.casefold():
            return c
    found = difflib.get_close_matches(name, columns, n=1, cutoff=0.6)
    if found:
        return found[0]
    contains = [c for c in columns if name.casefold() in c.casefold()]
    return contains[0] if len(contains) == 1 else None


async def _version_step(
    db: AsyncSession, project: str, inputs: list[Graph], read: dict[str, int], column: str
) -> str | None:
    """When the version the run read lacks the column and another version has it:
    update to latest, or pin the newest version that has it."""
    for node in inputs:
        cfg = _config(node)
        dataset, pinned = cfg.get("dataset_id"), cfg.get("dataset_version")
        if not isinstance(dataset, str) or dataset not in read:
            continue
        rows = (
            await db.execute(
                select(DatasetVersion.version_number, DatasetVersion.schema_json)
                .join(Dataset)
                .where(Dataset.id == dataset, Dataset.project_id == project, Dataset.deleted_at.is_(None))
                .order_by(DatasetVersion.version_number.desc())
            )
        ).all()
        has = [n for n, schema in rows if any(isinstance(c, dict) and c.get("name") == column for c in schema or [])]
        if not rows or not has or read[dataset] in has:
            continue
        name, shown = visible(_label(node) or type_label(str(node.get("type")))), visible(column)
        if isinstance(pinned, int) and has[0] == rows[0][0]:
            return f"Or select Update to latest on {name}: version {has[0]} has {shown}."
        return f"Or pin {name} to version {has[0]}, which has {shown}."
    return None


def _dropped_by(column: str, upstream: list[str], edges: list[Graph], by_id: dict[object, Graph]) -> str | None:
    """The upstream node whose input had ``column`` and whose output did not."""

    def outputs(node_id: object) -> list[object]:
        columns = (by_id.get(node_id) or {}).get("columns")
        return columns if isinstance(columns, list) else []

    for node_id in upstream:
        sources = [e.get("source") for e in edges if e.get("target") == node_id]
        if column not in outputs(node_id) and any(column in outputs(s) for s in sources):
            return node_id
    return None


def _ancestors(node_id: str, edges: list[Graph]) -> list[str]:
    seen: list[str] = []
    frontier = [node_id]
    while frontier:
        current = frontier.pop()
        for e in edges:
            if e.get("target") == current and e.get("source") not in seen:
                seen.append(e["source"])
                frontier.append(e["source"])
    return seen


async def diagnose(db: AsyncSession, project: str, run: FlowRun, nodes: list[Graph]) -> Diagnosis:
    """Classify the run's failure from its node results first, its error text second."""
    raw = run.error_message or ""
    lowered = _LITERALS.sub("''", raw.lower())
    ran = run.graph_snapshot_json if isinstance(run.graph_snapshot_json, dict) else {}
    ran_nodes = {n["id"]: n for n in ran.get("nodes") or [] if isinstance(n, dict) and isinstance(n.get("id"), str)}
    edges = [e for e in ran.get("edges") or [] if isinstance(e, dict)]
    current = {n["id"]: (i, n) for i, n in enumerate(nodes)}
    results = [r for r in run.node_results_json or [] if isinstance(r, dict)]
    failed = next((r for r in results if r.get("status") == "failed"), None)

    def located(kind: DiagnosisKind, node_id: str | None) -> Diagnosis:
        index, node = current.get(node_id or "", (None, None))
        source = node or ran_nodes.get(node_id or "") or {}
        result = failed if failed and failed.get("node_id") == node_id else {}
        label = _label(source) or result.get("label")
        node_type = source.get("type") or result.get("type")
        return Diagnosis(
            kind,
            node_id if index is not None else None,
            node_type if isinstance(node_type, str) else None,
            visible(label) if isinstance(label, str) else None,
            index,
        )

    pattern = next((kind for kind, p in _PATTERNS if p.search(lowered)), None)
    if failed is None or not isinstance(failed.get("node_id"), str):
        if pattern == "input_unavailable":
            # The stored error names the dataset id; match it against the canvas inputs.
            source = next(
                (n["id"] for n in nodes if n["type"] in INPUTS and str(_config(n).get("dataset_id") or "\0") in raw),
                None,
            )
            return located("input_unavailable", source)
        return Diagnosis(pattern or "unknown")
    node_id = failed["node_id"]
    node = ran_nodes.get(node_id) or current.get(node_id, (0, {}))[1]
    node_type = node.get("type") or failed.get("type")
    upstream = _ancestors(node_id, edges)
    by_id = {r.get("node_id"): r for r in results}
    columns = list(
        dict.fromkeys(
            str(c)
            for e in edges
            if e.get("target") == node_id
            for c in (by_id.get(e.get("source")) or {}).get("columns") or []
        )
    )
    if node_type == "pythonTransform":
        return located("python_transform", node_id)
    # Checked on its own: an earlier kind's wording can also appear inside a column name.
    missing = _missing(raw, node, columns) if node and _MISSING.search(lowered) else None
    if missing is not None:
        match = closest(missing, columns)
        found = located("missing_column", node_id)
        dropper = _dropped_by(missing, upstream, edges, by_id)
        if dropper is not None:
            # The input had the column; a step in between removed it, so no version helps.
            step = located("missing_column", dropper)
            kind = type_label(step.node_type or "")
            name = f"{step.label} ({kind})" if step.label else kind
            found.alternative = f"{name} before this step drops or renames {visible(missing)}."
        else:
            read = {
                d["dataset_id"]: d["version_number"]
                for d in run.input_datasets_json or []
                if isinstance(d, dict)
                and isinstance(d.get("dataset_id"), str)
                and isinstance(d.get("version_number"), int)
            }
            inputs = [ran_nodes[i] for i in upstream if i in ran_nodes and ran_nodes[i].get("type") in INPUTS]
            found.alternative = await _version_step(db, project, inputs, read, missing)
        found.missing, found.columns = visible(missing), [visible(c) for c in columns]
        found.closest = visible(match) if match else None
        label = _label(current[node_id][1]) if node_id in current else None
        found.exact = all(visible(n) == n for n in (missing, match or "", label or ""))
        return found
    if node_type == "join" and _JOIN_TYPES.search(lowered):
        return located("join_key_type", node_id)
    return located(pattern or "unknown", node_id)
