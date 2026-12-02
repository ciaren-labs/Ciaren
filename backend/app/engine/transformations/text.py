# SPDX-License-Identifier: AGPL-3.0-only
import re
from typing import Any

from app.engine.backends.base import AnyFrame, EngineBackend
from app.engine.transformations.base import BaseTransformation, pd_assign_args


def _rust_regex_unsupported_construct(pattern: str) -> str | None:
    in_character_class = False
    class_can_close = False
    index = 0
    while index < len(pattern):
        char = pattern[index]
        if char == "\\":
            if (
                not in_character_class
                and index + 1 < len(pattern)
                and pattern[index + 1] in "123456789"
            ):
                return "backreferences"
            if in_character_class:
                class_can_close = False
            index += 2
            continue
        if in_character_class:
            if class_can_close and char == "^":
                index += 1
                continue
            if char == "]" and not class_can_close:
                in_character_class = False
            else:
                class_can_close = False
            index += 1
            continue
        if char == "[":
            in_character_class = True
            class_can_close = True
            index += 1
            continue
        if pattern.startswith(("(?=", "(?!", "(?<=", "(?<!"), index):
            return "look-around assertions"
        if pattern.startswith("(?P=", index):
            return "backreferences"
        index += 1
    return None


class ReplaceValuesTransformation(BaseTransformation):
    type = "replaceValues"

    def validate_config(self, config: dict[str, Any]) -> None:
        if not config.get("column"):
            raise ValueError("replaceValues requires a 'column'.")
        if "to_replace" not in config or "value" not in config:
            raise ValueError("replaceValues requires 'to_replace' and 'value'.")

    def execute(
        self, engine: EngineBackend, inputs: dict[str, AnyFrame], config: dict[str, Any]
    ) -> dict[str, AnyFrame]:
        result = engine.replace_values(
            inputs["in"],
            config["column"],
            config["to_replace"],
            config["value"],
            bool(config.get("regex", False)),
        )
        return {"out": result}

    def to_python_code(self, input_vars: dict[str, str], output_vars: dict[str, str], config: dict[str, Any]) -> str:
        src, dst = input_vars["in"], output_vars["out"]
        col = config["column"]
        extra = ", regex=True" if config.get("regex") else ""
        value = f"lambda _d: _d[{col!r}].replace({config['to_replace']!r}, {config['value']!r}{extra})"
        return f"{dst} = {src}.assign({pd_assign_args({col: value})})"

    def to_polars_code(self, input_vars: dict[str, str], output_vars: dict[str, str], config: dict[str, Any]) -> str:
        src, dst = input_vars["in"], output_vars["out"]
        col = config["column"]
        if config.get("regex"):
            return (
                f"{dst} = {src}.with_columns(pl.col({col!r}).cast(pl.Utf8)"
                f".str.replace_all({config['to_replace']!r}, {config['value']!r}))"
            )
        return f"{dst} = {src}.with_columns(pl.col({col!r}).replace({config['to_replace']!r}, {config['value']!r}))"


class StringTransformTransformation(BaseTransformation):
    type = "stringTransform"

    # Argument-free operations: name -> (pandas str method, polars str expr).
    _SIMPLE_OPS = {
        "lower": ("lower", "to_lowercase()"),
        "upper": ("upper", "to_uppercase()"),
        "strip": ("strip", "strip_chars()"),
        "lstrip": ("lstrip", "strip_chars_start()"),
        "rstrip": ("rstrip", "strip_chars_end()"),
        "title": ("title", "to_titlecase()"),
        # capitalize is special-cased in to_polars_code (no direct polars method).
        "capitalize": ("capitalize", None),
        "len": ("len", "len_chars()"),
    }
    _VALID_OPS = set(_SIMPLE_OPS) | {"replace", "pad", "regex_extract"}

    def validate_config(self, config: dict[str, Any]) -> None:
        if not config.get("column"):
            raise ValueError("stringTransform requires a 'column'.")
        op = config.get("operation")
        if op not in self._VALID_OPS:
            raise ValueError(f"stringTransform 'operation' must be one of {sorted(self._VALID_OPS)}.")
        if op == "replace" and "find" not in config:
            raise ValueError("stringTransform 'replace' requires a 'find' value.")
        if op == "pad" and not isinstance(config.get("width"), int):
            raise ValueError("stringTransform 'pad' requires an integer 'width'.")
        if op == "regex_extract":
            pattern = config.get("pattern")
            if pattern is None or pattern == "":
                raise ValueError("stringTransform 'regex_extract' requires a non-empty 'pattern'.")
            if not isinstance(pattern, str):
                raise ValueError(
                    "stringTransform 'regex_extract' 'pattern' must be a string, "
                    f"got {type(pattern).__name__}."
                )
            try:
                compiled = re.compile(pattern)
            except re.error as exc:
                detail = str(exc).rstrip(".")
                raise ValueError(f"stringTransform 'regex_extract' 'pattern' is invalid: {detail}.") from exc
            unsupported = _rust_regex_unsupported_construct(pattern)
            if unsupported:
                raise ValueError(
                    "stringTransform 'regex_extract' 'pattern' must not use "
                    f"{unsupported}, which Polars does not support."
                )
            group = config.get("group", 1)
            if not isinstance(group, int) or isinstance(group, bool):
                raise ValueError(
                    "stringTransform 'regex_extract' 'group' must be an integer capture group number, "
                    f"got {group!r}."
                )
            if group < 1 or group > compiled.groups:
                raise ValueError(
                    "stringTransform 'regex_extract' 'group' must select a capture group "
                    f"from 1 to {compiled.groups}, got {group}."
                )

    def execute(
        self, engine: EngineBackend, inputs: dict[str, AnyFrame], config: dict[str, Any]
    ) -> dict[str, AnyFrame]:
        result = engine.string_transform(
            inputs["in"],
            config["column"],
            config["operation"],
            find=config.get("find"),
            replace_with=config.get("replace_with", ""),
            width=config.get("width"),
            fill_char=config.get("fill_char", " "),
            side=config.get("side", "left"),
            pattern=config.get("pattern"),
            group=config.get("group", 1),
        )
        return {"out": result}

    def to_python_code(self, input_vars: dict[str, str], output_vars: dict[str, str], config: dict[str, Any]) -> str:
        src, dst = input_vars["in"], output_vars["out"]
        col = config["column"]
        op = config["operation"]
        accessor = f"_d[{col!r}].astype('string').str"
        if op in self._SIMPLE_OPS:
            method = self._SIMPLE_OPS[op][0]
            call = f"{accessor}.{method}()"
        elif op == "replace":
            call = f"{accessor}.replace({config['find']!r}, {config.get('replace_with', '')!r})"
        elif op == "regex_extract":
            group = config.get("group", 1) - 1
            call = f"{accessor}.extract({config['pattern']!r}, expand=True).iloc[:, {group}]"
        else:  # pad
            side = config.get("side", "left")
            call = f"{accessor}.pad({config['width']!r}, side={side!r}, fillchar={config.get('fill_char', ' ')!r})"
        return f"{dst} = {src}.assign({pd_assign_args({col: f'lambda _d: {call}'})})"

    def to_polars_code(self, input_vars: dict[str, str], output_vars: dict[str, str], config: dict[str, Any]) -> str:
        src, dst = input_vars["in"], output_vars["out"]
        col = config["column"]
        op = config["operation"]
        base = f"pl.col({col!r}).cast(pl.Utf8).str"
        if op == "capitalize":
            # pandas capitalize: first char upper, the rest lower (whole string).
            expr = f"({base}.slice(0, 1).str.to_uppercase() + {base}.slice(1).str.to_lowercase())"
        elif op in self._SIMPLE_OPS:
            expr = f"{base}.{self._SIMPLE_OPS[op][1]}"
        elif op == "replace":
            expr = f"{base}.replace_all({config['find']!r}, {config.get('replace_with', '')!r}, literal=True)"
        elif op == "regex_extract":
            expr = f"{base}.extract({config['pattern']!r}, {config.get('group', 1)})"
        else:  # pad
            method = "pad_end" if config.get("side") == "right" else "pad_start"
            expr = f"{base}.{method}({config['width']!r}, {config.get('fill_char', ' ')!r})"
        # No .alias(): every branch roots at pl.col(col) with name-preserving ops.
        return f"{dst} = {src}.with_columns({expr})"


class SplitColumnTransformation(BaseTransformation):
    """Split a text column into several columns by a delimiter or regex groups."""

    type = "splitColumn"

    _MODES = {"delimiter", "regex"}

    def validate_config(self, config: dict[str, Any]) -> None:
        if not config.get("column"):
            raise ValueError("splitColumn requires a 'column'.")
        into = config.get("into")
        if not isinstance(into, list) or not into:
            raise ValueError("splitColumn requires a non-empty 'into' list.")
        mode = config.get("mode", "delimiter")
        if mode not in self._MODES:
            raise ValueError(f"splitColumn 'mode' must be one of {sorted(self._MODES)}.")
        if mode == "delimiter" and not config.get("delimiter"):
            raise ValueError("splitColumn delimiter mode requires a 'delimiter'.")
        if mode == "regex" and not config.get("pattern"):
            raise ValueError("splitColumn regex mode requires a 'pattern'.")

    def execute(
        self, engine: EngineBackend, inputs: dict[str, AnyFrame], config: dict[str, Any]
    ) -> dict[str, AnyFrame]:
        return {
            "out": engine.split_column(
                inputs["in"],
                config["column"],
                config["into"],
                config.get("mode", "delimiter"),
                config.get("delimiter", ""),
                config.get("pattern", ""),
                bool(config.get("keep_original", True)),
            )
        }

    def _parts_expr(self, src: str, col: str, config: dict[str, Any]) -> str:
        accessor = f"{src}[{col!r}].astype('string').str"
        if config.get("mode", "delimiter") == "regex":
            return f"{accessor}.extract({config['pattern']!r})"
        delimiter = config["delimiter"]
        # A one-character separator is already literal by default; only longer
        # ones need regex=False to avoid regex interpretation.
        regex_arg = "" if isinstance(delimiter, str) and len(delimiter) == 1 else ", regex=False"
        return f"{accessor}.split({delimiter!r}, expand=True{regex_arg})"

    def to_python_code(self, input_vars: dict[str, str], output_vars: dict[str, str], config: dict[str, Any]) -> str:
        src, dst = input_vars["in"], output_vars["out"]
        col, into = config["column"], config["into"]
        items = {name: f"(_parts[{i}] if {i} in _parts.columns else pd.NA)" for i, name in enumerate(into)}
        lines = [
            f"_parts = {self._parts_expr(src, col, config)}",
            f"{dst} = {src}.assign({pd_assign_args(items)})",
        ]
        if not config.get("keep_original", True) and col not in into:
            lines.append(f"{dst} = {dst}.drop(columns=[{col!r}])")
        return "\n".join(lines)

    def to_polars_code(self, input_vars: dict[str, str], output_vars: dict[str, str], config: dict[str, Any]) -> str:
        src, dst = input_vars["in"], output_vars["out"]
        col, into = config["column"], config["into"]
        base = f"pl.col({col!r}).cast(pl.Utf8).str"
        if config.get("mode", "delimiter") == "regex":
            exprs = ", ".join(
                f"{base}.extract({config['pattern']!r}, {i + 1}).alias({name!r})" for i, name in enumerate(into)
            )
        else:
            exprs = ", ".join(
                f"{base}.split({config['delimiter']!r}).list.get({i}, null_on_oob=True).alias({name!r})"
                for i, name in enumerate(into)
            )
        code = f"{dst} = {src}.with_columns([{exprs}])"
        if not config.get("keep_original", True) and col not in into:
            code += f"\n{dst} = {dst}.drop({col!r})"
        return code


class MapValuesTransformation(BaseTransformation):
    """Map column values via a lookup dict (CASE-WHEN-lite), with optional default."""

    type = "mapValues"

    def validate_config(self, config: dict[str, Any]) -> None:
        if not config.get("column"):
            raise ValueError("mapValues requires a 'column'.")
        mapping = config.get("mapping")
        if not isinstance(mapping, dict) or not mapping:
            raise ValueError("mapValues requires a non-empty 'mapping' object.")

    def _use_default(self, config: dict[str, Any]) -> bool:
        return bool(config.get("use_default", "default" in config))

    def execute(
        self, engine: EngineBackend, inputs: dict[str, AnyFrame], config: dict[str, Any]
    ) -> dict[str, AnyFrame]:
        return {
            "out": engine.map_values(
                inputs["in"],
                config["column"],
                config.get("new_column") or None,
                config["mapping"],
                config.get("default"),
                bool(self._use_default(config)),
            )
        }

    def to_python_code(self, input_vars: dict[str, str], output_vars: dict[str, str], config: dict[str, Any]) -> str:
        src, dst = input_vars["in"], output_vars["out"]
        col = config["column"]
        target = config.get("new_column") or col
        mapping = config["mapping"]
        if self._use_default(config):
            mapped = (
                f"lambda _d: _d[{col!r}].map({mapping!r})"
                f".where(_d[{col!r}].isin({list(mapping)!r}), {config.get('default')!r})"
            )
        else:
            mapped = f"lambda _d: _d[{col!r}].replace({mapping!r})"
        return f"{dst} = {src}.assign({pd_assign_args({target: mapped})})"

    def to_polars_code(self, input_vars: dict[str, str], output_vars: dict[str, str], config: dict[str, Any]) -> str:
        src, dst = input_vars["in"], output_vars["out"]
        col = config["column"]
        target = config.get("new_column") or col
        mapping = config["mapping"]
        if self._use_default(config):
            expr = f"pl.col({col!r}).replace_strict({mapping!r}, default={config.get('default')!r})"
        else:
            expr = f"pl.col({col!r}).replace({mapping!r})"
        if target != col:
            expr += f".alias({target!r})"
        return f"{dst} = {src}.with_columns({expr})"
