# SPDX-License-Identifier: AGPL-3.0-only
"""Numeric cleaning/shaping nodes: outlier handling, rounding, binning."""

from typing import Any, Callable

from app.engine.backends.base import (
    BIN_EQUALWIDTH_INFINITE_ERROR,
    BIN_QUANTILE_NAN_ERROR,
    AnyFrame,
    EngineBackend,
)
from app.engine.transformations.base import BaseTransformation, pd_assign_args


def _codegen_num(value: Any, cast: Callable[[Any], Any]) -> Any:
    """Coerce a numeric config value for code generation, but pass a flow-parameter
    reference (a ``CodeRef`` injected by the code generator) through untouched so it
    renders as a variable. Plain values and legacy strings are coerced as before."""
    if isinstance(value, (int, float, str)):
        return cast(value)
    return value


class RemoveOutliersTransformation(BaseTransformation):
    type = "removeOutliers"
    # The emitted polars loop computes per-column bounds via series subscripts
    # (df[_col].quantile(...)), which a LazyFrame doesn't support.
    polars_lazy_safe = False

    _METHODS = {"iqr", "zscore", "percentile"}
    _ACTIONS = {"drop", "clip"}

    def validate_config(self, config: dict[str, Any]) -> None:
        if not config.get("columns"):
            raise ValueError("removeOutliers requires a non-empty 'columns' list.")
        if config.get("method", "iqr") not in self._METHODS:
            raise ValueError(f"removeOutliers 'method' must be one of {sorted(self._METHODS)}.")
        if config.get("action", "drop") not in self._ACTIONS:
            raise ValueError(f"removeOutliers 'action' must be one of {sorted(self._ACTIONS)}.")

    def _params(self, config: dict[str, Any]) -> tuple[float, float, float, float]:
        return (
            float(config.get("factor", 1.5)),
            float(config.get("threshold", 3.0)),
            float(config.get("lower", 1.0)),
            float(config.get("upper", 99.0)),
        )

    def execute(
        self, engine: EngineBackend, inputs: dict[str, AnyFrame], config: dict[str, Any]
    ) -> dict[str, AnyFrame]:
        factor, threshold, lower, upper = self._params(config)
        return {
            "out": engine.remove_outliers(
                inputs["in"],
                config["columns"],
                config.get("method", "iqr"),
                config.get("action", "drop"),
                factor,
                threshold,
                lower,
                upper,
            )
        }

    def _bounds_lines(self, config: dict[str, Any], series: str) -> str:
        """Lines (indented one loop-body level) that set ``_lo, _hi`` from ``series``.

        Every helper identifier is underscore-prefixed: the ``_`` namespace is
        reserved for generated temps (flow parameters may not start with ``_``,
        see ``app.engine.parameters``), so a parameter can never be clobbered."""
        method = config.get("method", "iqr")
        # Code generation only: pass parameter references through as variables.
        factor = _codegen_num(config.get("factor", 1.5), float)
        threshold = _codegen_num(config.get("threshold", 3.0), float)
        lower = _codegen_num(config.get("lower", 1.0), float)
        upper = _codegen_num(config.get("upper", 99.0), float)
        if method == "iqr":
            return (
                f"_q1, _q3 = {series}.quantile(0.25), {series}.quantile(0.75)\n"
                f"    _iqr = _q3 - _q1\n"
                f"    _lo, _hi = _q1 - {factor!r} * _iqr, _q3 + {factor!r} * _iqr"
            )
        if method == "zscore":
            return (
                f"_lo = {series}.mean() - {threshold!r} * {series}.std()\n"
                f"    _hi = {series}.mean() + {threshold!r} * {series}.std()"
            )
        return f"_lo, _hi = {series}.quantile({lower!r} / 100), {series}.quantile({upper!r} / 100)"

    def to_python_code(self, input_vars: dict[str, str], output_vars: dict[str, str], config: dict[str, Any]) -> str:
        src, dst = input_vars["in"], output_vars["out"]
        action = config.get("action", "drop")
        columns = config["columns"]
        if len(columns) == 1 and isinstance(columns[0], str):
            # One column: spell the bounds out instead of a one-iteration loop.
            col = columns[0]
            bounds = self._bounds_lines(config, "_s").replace("\n    ", "\n")
            body = (
                f"{dst} = {src}.assign(**{{{col!r}: _s.clip(_lo, _hi)}})"
                if action == "clip"
                else f"{dst} = {src}[_s.between(_lo, _hi) | _s.isna()]"
            )
            return f"_s = {src}[{col!r}]\n{bounds}\n{body}"
        bounds = self._bounds_lines(config, "_s")
        header = f"{dst} = {src}.copy()" if action == "clip" else f"{dst} = {src}"
        body = (
            f"{dst}[_col] = _s.clip(_lo, _hi)"
            if action == "clip"
            else f"{dst} = {dst}[_s.between(_lo, _hi) | _s.isna()]"
        )
        return f"{header}\nfor _col in {columns!r}:\n    _s = {dst}[_col]\n    {bounds}\n    {body}"

    def to_polars_code(self, input_vars: dict[str, str], output_vars: dict[str, str], config: dict[str, Any]) -> str:
        src, dst = input_vars["in"], output_vars["out"]
        action = config.get("action", "drop")
        columns = config["columns"]
        if len(columns) == 1 and isinstance(columns[0], str):
            col = columns[0]
            bounds = self._bounds_lines(config, f"{src}[{col!r}]").replace("\n    ", "\n")
            body = (
                f"{dst} = {src}.with_columns(pl.col({col!r}).clip(_lo, _hi))"
                if action == "clip"
                else f"{dst} = {src}.filter(pl.col({col!r}).is_between(_lo, _hi) | pl.col({col!r}).is_null())"
            )
            return f"{bounds}\n{body}"
        bounds = self._bounds_lines(config, f"{dst}[_col]")
        body = (
            f"{dst} = {dst}.with_columns(pl.col(_col).clip(_lo, _hi))"
            if action == "clip"
            else f"{dst} = {dst}.filter(pl.col(_col).is_between(_lo, _hi) | pl.col(_col).is_null())"
        )
        return f"{dst} = {src}\nfor _col in {config['columns']!r}:\n    {bounds}\n    {body}"


class RoundNumbersTransformation(BaseTransformation):
    type = "roundNumbers"

    def validate_config(self, config: dict[str, Any]) -> None:
        if not config.get("columns"):
            raise ValueError("roundNumbers requires a non-empty 'columns' list.")
        if not isinstance(config.get("decimals", 0), int):
            raise ValueError("roundNumbers 'decimals' must be an integer.")

    def execute(
        self, engine: EngineBackend, inputs: dict[str, AnyFrame], config: dict[str, Any]
    ) -> dict[str, AnyFrame]:
        return {"out": engine.round_columns(inputs["in"], config["columns"], int(config.get("decimals", 0)))}

    def to_python_code(self, input_vars: dict[str, str], output_vars: dict[str, str], config: dict[str, Any]) -> str:
        src, dst = input_vars["in"], output_vars["out"]
        decimals = _codegen_num(config.get("decimals", 0), int)
        # df.round accepts a {column: decimals} dict — the idiomatic spelling.
        # (It silently skips a non-numeric column where the engine raises; a
        # script that keeps working is the benign side of that divergence.)
        rounds = ", ".join(f"{c!r}: {decimals!r}" for c in config["columns"])
        return f"{dst} = {src}.round({{{rounds}}})"

    def to_polars_code(self, input_vars: dict[str, str], output_vars: dict[str, str], config: dict[str, Any]) -> str:
        src, dst = input_vars["in"], output_vars["out"]
        decimals = _codegen_num(config.get("decimals", 0), int)
        columns = config["columns"]
        # pl.col takes several names at once — no comprehension needed.
        names = ", ".join(repr(c) for c in columns)
        return f"{dst} = {src}.with_columns(pl.col({names}).round({decimals!r}))"


class BinColumnTransformation(BaseTransformation):
    type = "binColumn"
    # equalwidth needs the column min/max as concrete numbers for its edge
    # list — computed via series subscripts a LazyFrame doesn't support.
    polars_lazy_safe = False

    def polars_lazy_safe_for(self, config: dict[str, Any]) -> bool:
        # quantile mode is a pure expression (quantile edges) — no reason to
        # break the lazy plan for it.
        return bool(config.get("method", "equalwidth") == "quantile")

    _METHODS = {"equalwidth", "quantile"}

    def validate_config(self, config: dict[str, Any]) -> None:
        if not config.get("column"):
            raise ValueError("binColumn requires a 'column'.")
        if not config.get("new_column"):
            raise ValueError("binColumn requires a 'new_column'.")
        bins = config.get("bins", 4)
        if not isinstance(bins, int) or bins < 2:
            raise ValueError("binColumn 'bins' must be an integer >= 2.")
        if config.get("method", "equalwidth") not in self._METHODS:
            raise ValueError(f"binColumn 'method' must be one of {sorted(self._METHODS)}.")
        self._check_label_count(bins, config.get("labels") or None)

    @staticmethod
    def _check_label_count(bins: Any, labels: list[str] | None) -> None:
        # The quantile export maps labels by position instead of letting pd.cut
        # count them, so a mismatch must fail here rather than mislabel a bin.
        if labels and isinstance(bins, int) and len(labels) != bins:
            raise ValueError(f"binColumn needs one label per bin: {bins} bins, {len(labels)} labels.")

    def execute(
        self, engine: EngineBackend, inputs: dict[str, AnyFrame], config: dict[str, Any]
    ) -> dict[str, AnyFrame]:
        return {
            "out": engine.bin_column(
                inputs["in"],
                config["column"],
                config["new_column"],
                config.get("method", "equalwidth"),
                int(config.get("bins", 4)),
                config.get("labels") or None,
            )
        }

    def to_python_code(self, input_vars: dict[str, str], output_vars: dict[str, str], config: dict[str, Any]) -> str:
        src, dst = input_vars["in"], output_vars["out"]
        col, new = config["column"], config["new_column"]
        bins = _codegen_num(config.get("bins", 4), int)
        labels = config.get("labels") or None
        label_arg = f", labels={labels!r}" if labels else ""
        prelude = ""
        if config.get("method", "equalwidth") == "quantile":
            # Same edges and labels as PandasEngine.bin_column, which mirrors
            # Polars' qcut so the pandas and Polars scripts agree.
            prelude = (
                "# Interior quantile edges, computed like Polars' qcut\n"
                f"_s = {src}[{col!r}].dropna().astype(float).sort_values().tolist()\n"
                f"_nc = len({src}) - len(_s)\n"
                "_edges = []\n"
                f"for _k in range(1, {bins!r} if _s else 1):\n"
                f"    _f = (len(_s) - 1) * (_k / {bins!r}) + _nc\n"
                "    _i = int(_f) - _nc\n"
                "    _lo, _hi = _s[_i], _s[min(_i + 1, len(_s) - 1)]\n"
                "    _edges.append(_lo if _lo == _hi else (_f - int(_f)) * (_hi - _lo) + _lo)\n"
                "_u = sorted(set(_edges))\n"
            )
            if labels:
                self._check_label_count(bins, labels)
                prelude += f"_labels = [{labels!r}[_edges.index(_e)] for _e in _u] + [{labels[-1]!r}]\n"
                label_arg = ", labels=_labels, ordered=False"
            binned = f"pd.cut({src}[{col!r}], [-float('inf'), *_u, float('inf')]{label_arg})"
        else:
            binned = f"pd.cut({src}[{col!r}], bins={bins!r}{label_arg})"
        # astype('string'), not str: the nullable dtype keeps NaN as <NA>
        # instead of the literal text "nan" (mirrors PandasEngine.bin_column).
        value = binned + ".astype('string')"
        return f"{prelude}{dst} = {src}.assign({pd_assign_args({new: value})})"

    def to_polars_code(self, input_vars: dict[str, str], output_vars: dict[str, str], config: dict[str, Any]) -> str:
        src, dst = input_vars["in"], output_vars["out"]
        col, new = config["column"], config["new_column"]
        bins = _codegen_num(config.get("bins", 4), int)
        labels = config.get("labels") or None
        # Mirrors polars_engine._right_closed_bins: (a, b] bins from comparisons,
        # since Expr.cut/qcut are deprecated in Polars 2.0 and their successors
        # do not exist in Polars 1.x.
        code = f"_x = pl.col({col!r}).cast(pl.Float64)\n"
        if config.get("method", "equalwidth") == "quantile":
            # A lazy plan cannot raise directly: a strict cast of the message text
            # fails the run where the engine raises ValueError.
            nan_error = BIN_QUANTILE_NAN_ERROR.format(column=col)
            code += (
                "# Linear quantiles of the sorted values, NaN counted as missing\n"
                "_edges = [_x.fill_nan(None).sort().quantile(i / "
                f"{bins!r}, interpolation='linear') for i in range(1, {bins!r})]\n"
                "# Infinite values can make an edge NaN; fail instead of binning every row first\n"
                "_edges = [pl.coalesce(pl.when(_e.is_nan())"
                f".then(pl.lit({nan_error!r})).cast(pl.Float64, strict=True), _e) for _e in _edges]\n"
            )
        else:
            infinite_error = BIN_EQUALWIDTH_INFINITE_ERROR.format(column=col)
            code += (
                f"_lo, _hi = {src}[{col!r}].min(), {src}[{col!r}].max()\n"
                "if not (abs(_lo) < float('inf') and abs(_hi) < float('inf')):\n"
                f"    raise ValueError({infinite_error!r})\n"
                "if _lo == _hi:\n"
                "    # One distinct value: widen the range by 0.1% like pandas' cut\n"
                "    _lo -= 0.001 * abs(_lo) if _lo != 0 else 0.001\n"
                "    _hi += 0.001 * abs(_hi) if _hi != 0 else 0.001\n"
                f"_edges = [pl.lit(_lo + (_hi - _lo) / {bins!r} * i) for i in range(1, {bins!r})]\n"
            )
        if labels:
            code += f"_labels = [pl.lit(_label) for _label in {labels!r}]\n"
        else:
            code += (
                "_text = [pl.lit('-inf'), *(_e.cast(pl.Utf8).str.replace(r'\\.0$', '') for _e in _edges), "
                "pl.lit('inf')]\n"
                "_labels = [pl.format('({}, {}]', _a, _b) for _a, _b in zip(_text, _text[1:])]\n"
            )
        return code + (
            "_bins = pl.when(_x.is_nan()).then(None)\n"
            "for _e, _label in zip(_edges, _labels):\n"
            "    _bins = _bins.when(_x <= _e).then(_label)\n"
            f"{dst} = {src}.with_columns(_bins.when(_x.is_not_null()).then(_labels[-1]).alias({new!r}))"
        )
