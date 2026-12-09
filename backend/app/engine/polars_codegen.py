# SPDX-License-Identifier: AGPL-3.0-only
"""Generate readable **polars** code for a flow graph.

Thin driver mirroring :class:`app.engine.codegen.CodeGenerator` (pandas): it
handles input-read / output-write / SQL / storage nodes inline and delegates
every transformation node to its own ``to_polars_code`` method, so each node's
polars mapping lives next to its ``execute`` and ``to_python_code``. Input
frames are named after their dataset file or SQL table (``df_sales =
pl.read_csv('sales.csv')``, see
:func:`app.engine.codegen_common.frame_var_name`). On linear chains a node
writes its result back into its input's variable (``df_1 = df_1.drop_nulls()``)
instead of minting a new ``df_N`` — see
:func:`app.engine.codegen_common.reusable_output_var` — and final passes fuse
each run of such statements into one fluent chained expression
(:func:`app.engine.codegen_common.fuse_method_chains`) separated by blank lines
(:func:`app.engine.codegen_common.insert_paragraph_breaks`).

Two opt-in modes:

- ``lazy=True`` builds a single ``LazyFrame`` query (``scan_csv`` → … →
  ``collect()``) so polars applies projection / predicate pushdown and join
  optimization. The transformation bodies are expression-based and run on a
  ``LazyFrame`` unchanged; the few eager-only nodes (``pivot``, ``sample``, see
  ``polars_lazy_safe``) are materialized in place with ``.collect()`` /
  ``.lazy()``.
- ``free_intermediates=True`` (eager mode only) emits ``del`` once each
  intermediate's last consumer has run, lowering peak memory. It is a no-op in
  lazy mode, where the named variables are query plans, not materialized data.
"""

import re
from typing import Any

from app.engine.codegen_common import (
    DelScheduler,
    OutputNames,
    assert_params_do_not_shadow_imports,
    claim_name,
    collect_input_vars,
    dialect_needs_decode,
    edge_source_var,
    excel_write_lines,
    file_output_path,
    frame_var_name,
    fuse_method_chains,
    incoming_by_target,
    insert_paragraph_breaks,
    last_consumer_index,
    ordered_imports,
    parameter_names,
    placeholder_input_path,
    polars_dialect_kwargs,
    reusable_output_var,
    sql_engine_var,
    strip_self_assign,
)
from app.engine.graph import topological_sort, validate_graph
from app.engine.ingest import config_parse_options
from app.engine.node_kinds import (
    FILE_INPUT_TYPE,
    FILE_OUTPUT_TYPE,
    SQL_INPUT_TYPE,
    SQL_OUTPUT_TYPE,
    STORAGE_INPUT_TYPE,
    STORAGE_OUTPUT_TYPE,
    edge_carries_model,
    input_source_type,
    model_output_handles,
    output_handles,
    output_source_type,
)
from app.engine.registry import get_transformation
from app.engine.sql_codegen import graph_has_sql, sql_secret_imports


def _decoded_csv_read_lines(var: str, path: Any, source_type: str, dialect: dict[str, Any], lazy: bool) -> list[str]:
    """Read a non-UTF-8 CSV/TSV: polars only reads UTF-8, so decode via Python
    and parse the UTF-8 bytes — eager even in lazy mode (scan_csv cannot
    re-encode a file). The separator is built explicitly: TSV always needs the
    tab (polars_dialect_kwargs never emits it for tsv, and the decimal flag being
    present must not displace it)."""
    suffix = ".lazy()" if lazy else ""
    sep_kwargs = ""
    if source_type == "tsv":
        sep_kwargs += ', separator="\\t"'
    elif dialect.get("delimiter", ",") != ",":
        sep_kwargs += f", separator={dialect['delimiter']!r}"
    if dialect.get("decimal", ".") == ",":
        sep_kwargs += ", decimal_comma=True"
    return [
        f"with open({path!r}, encoding={dialect['encoding']!r}) as _f:",
        f"    {var} = pl.read_csv(_f.read().encode(){sep_kwargs}){suffix}",
    ]


_INPUT_READ_BY_FORMAT = {
    "csv": "pl.read_csv",
    "tsv": "pl.read_csv",
    "excel": "pl.read_excel",
    "parquet": "pl.read_parquet",
    "json": "pl.read_json",
    "jsonl": "pl.read_ndjson",
}
_INPUT_SCAN_BY_FORMAT = {
    "csv": "pl.scan_csv",
    "tsv": "pl.scan_csv",
    "parquet": "pl.scan_parquet",
    "jsonl": "pl.scan_ndjson",
}
# fileOutput writes by its configured format. (method, kwargs, extension)
_FILE_OUTPUT_WRITE_PL = {
    "csv": ("write_csv", "", ".csv"),
    "tsv": ("write_csv", "separator='\\t'", ".tsv"),
    "excel": ("write_excel", "", ".xlsx"),
    "parquet": ("write_parquet", "", ".parquet"),
    "json": ("write_json", "", ".json"),
    "jsonl": ("write_ndjson", "", ".jsonl"),
    "text": ("write_csv", "include_header=False, separator='\\t'", ".txt"),
}


class PolarsCodeGenerator:
    def generate(
        self,
        graph: dict[str, Any],
        dataset_paths: dict[str, str],
        connections: dict[str, dict[str, Any]] | None = None,
        *,
        lazy: bool = False,
        free_intermediates: bool = False,
        parameter_lines: list[str] | None = None,
        dataset_parse_options: dict[str, dict[str, Any]] | None = None,
    ) -> str:
        validate_graph(graph)
        order = topological_sort(graph)
        connections = connections or {}

        nodes_by_id = {n["id"]: n for n in graph["nodes"]}
        incoming = incoming_by_target(graph)

        # Liveness feeds variable reuse on linear chains (df_1 = df_1.head(...))
        # in every mode. del additionally only makes sense for materializing
        # (eager) frames; a lazy variable is a query plan, freeing it reclaims
        # nothing.
        last_use = last_consumer_index(order, graph.get("edges", []))
        dels = DelScheduler(order, last_use, enabled=free_intermediates and not lazy)

        base_header = ["import polars as pl"]
        if graph_has_sql(graph):
            base_header = ordered_imports(
                ["import os", "import polars as pl", "from sqlalchemy import URL, create_engine"]
                + sql_secret_imports(connections)
            )
        # ML nodes emit pandas code; their imports (sklearn, numpy, and pandas when
        # their code references pd) are collected during the walk and merged into
        # the header so a polars flow with an ML node still produces a runnable script.
        lines: list[str] = []
        extra_imports: list[str] = []
        seen_imports: set[str] = set(base_header)
        helpers: dict[str, None] = {}  # distinct helper definitions, first-use order

        def add_imports(imports: list[str]) -> None:
            for imp in imports:
                if imp not in seen_imports:
                    seen_imports.add(imp)
                    extra_imports.append(imp)

        var_counter = 0
        eager_counter = 0
        # node id -> {output handle: variable}. Multi-output nodes (trainTestSplit,
        # mlTrain) expose several handles; downstream edges pick one via sourceHandle.
        node_outputs: dict[str, dict[str, str]] = {}
        engine_vars: dict[str, str] = {}
        # Names already claimed: flow parameters must not be clobbered by a
        # semantic input variable (a parameter named df_sales is legal).
        taken_names = parameter_names(parameter_lines)

        # For the lazy collect-once rule: each node's consumer edges with their
        # position and whether that consumer is a write sink. Edges are kept (not
        # just positions) so a multi-output node's handles are judged per variable.
        sink_types = {SQL_OUTPUT_TYPE, FILE_OUTPUT_TYPE, STORAGE_OUTPUT_TYPE}
        position = {nid: i for i, nid in enumerate(order)}
        consumer_edges: dict[str, list[tuple[int, dict[str, Any], bool]]] = {}
        for edge in graph.get("edges", []):
            if edge["source"] in position and edge["target"] in position:
                is_sink = nodes_by_id[edge["target"]]["type"] in sink_types
                consumer_edges.setdefault(edge["source"], []).append((position[edge["target"]], edge, is_sink))
        collected_sinks: set[str] = set()

        def next_var() -> str:
            nonlocal var_counter
            var_counter += 1
            return f"df_{var_counter}"

        def input_var(name_hint: str | None) -> str:
            """A semantic name for an input frame (sales.csv -> df_sales) when
            the hint yields one, else the next numbered df_N."""
            return frame_var_name(name_hint, taken_names) or next_var()

        def sink_frame(edge: dict[str, Any], idx: int) -> str:
            """The frame expression a write sink consumes. Eager variables pass
            through; a lazy plan must be collected — and when everything still
            waiting on *this variable* is also a sink, it is collected once into
            its own variable instead of recomputing the whole plan per sink."""
            src = edge_source_var(node_outputs, edge)
            if not lazy or src in collected_sinks:
                return src
            remaining = [
                is_sink
                for pos, e, is_sink in consumer_edges.get(edge["source"], [])
                if pos >= idx and edge_source_var(node_outputs, e) == src
            ]
            if len(remaining) > 1 and all(remaining):
                lines.append(f"{src} = {src}.collect()")
                collected_sinks.add(src)
                return src
            return f"{src}.collect()"

        def next_eager() -> str:
            nonlocal eager_counter
            eager_counter += 1
            return f"_eager_{eager_counter}"

        def source_var(edge: dict[str, Any]) -> str:
            return edge_source_var(node_outputs, edge)

        def engine_for(connection_id: str) -> str:
            return sql_engine_var(connection_id, connections, engine_vars, lines)

        names = OutputNames(taken_names, next_var)
        # Bridged outputs left as pandas frames (see keeps_pandas below).
        pandas_vars: set[str] = set()

        def bridged_only(node_id: str, var: str, node_out: dict[str, str]) -> bool:
            """Whether every consumer of ``var`` (one of ``node_id``'s outputs)
            is itself a pandas-bodied node."""
            for _pos, e, is_sink in consumer_edges.get(node_id, []):
                if edge_source_var({node_id: node_out}, e) != var:
                    continue
                if is_sink or not get_transformation(nodes_by_id[e["target"]]["type"]).emits_pandas_code:
                    return False
            return True

        def emit_pandas_bridge(
            idx: int,
            node_id: str,
            transformation: Any,
            edges_in: list[dict[str, Any]],
            handles: tuple[str, ...],
            config: dict[str, Any],
        ) -> None:
            """Run a pandas-bodied node (ML) inside the polars script: convert each
            polars *frame* input to pandas (``df_x_pd = df_x.to_pandas()``), run
            the pandas code, then lift frame outputs back to polars
            (``df_y = pl.from_pandas(df_y_pd)``).

            A ``model`` output stays a plain Python variable: Train exports emit
            fitted estimators, while definition nodes emit pandas reference
            frames for Cross-Validate. Neither undergoes Polars conversion. A
            node that preserves its input dtypes (trainTestSplit) keeps a frame
            output in pandas when only pandas-bodied nodes consume it: the
            round-trip through polars would change nothing. On a linear chain
            the output reuses the input's variables, as in the pandas driver
            (``df_x_pd = df_x_pd.copy()`` … ``df_x = pl.from_pandas(df_x_pd)``).
            """
            pdf_inputs: dict[str, str] = {}
            converted: dict[str, str] = {}
            for i, e in enumerate(edges_in):
                handle = e.get("targetHandle") or "in"
                if handle in pdf_inputs:
                    handle = f"{handle}_{i}"
                src_v = source_var(e)
                src_type = nodes_by_id[e["source"]]["type"]
                if edge_carries_model(src_type, e.get("sourceHandle")) or src_v in pandas_vars:
                    pdf_inputs[handle] = src_v  # model or pandas frame — pass through
                    continue
                if src_v not in converted:
                    pdf = claim_name(f"{src_v}_pd", taken_names)
                    # collect() first in lazy mode (the var is a query plan).
                    expr = f"{src_v}.collect().to_pandas()" if lazy else f"{src_v}.to_pandas()"
                    lines.append(f"{pdf} = {expr}")
                    converted[src_v] = pdf
                pdf_inputs[handle] = converted[src_v]
            node_type = nodes_by_id[node_id]["type"]
            pdf_inputs = names.code_inputs(node_type, pdf_inputs)
            model_handles = model_output_handles(node_type)
            reuse = names.reusable(
                node_type,
                transformation.export_var_stem,
                reusable_output_var(idx, edges_in, node_outputs, len(handles), last_use),
            )
            if reuse is not None and reuse in converted:
                dels.cancel(idx, reuse)
                outs = {handles[0]: reuse}
            else:
                reuse = None
                outs = names.for_node(node_type, handles, transformation.export_var_stem)
            keeps_pandas = {
                h
                for h in handles
                if h in model_handles
                or (transformation.preserves_input_dtypes and bridged_only(node_id, outs[h], outs))
            }
            if reuse is not None:
                pdf_outs = {handles[0]: converted[reuse]}
            else:
                pdf_outs = {
                    h: outs[h] if h in keeps_pandas else claim_name(f"{outs[h]}_pd", taken_names) for h in handles
                }
            code = strip_self_assign(transformation.to_polars_code(pdf_inputs, names.code_outputs(pdf_outs), config))
            # The bridge itself converts via .to_pandas()/pl.from_pandas; pandas
            # is imported only when the node's own code references pd.
            uses_pd = re.search(r"\bpd\.", code) is not None
            pandas_import = ["import pandas as pd"] if uses_pd else []
            add_imports([*pandas_import, *transformation.imports_for_inputs(config, pdf_inputs)])
            lines.append(code)
            suffix = ".lazy()" if lazy else ""
            for h in handles:
                if h in model_handles:
                    continue
                if h in keeps_pandas:
                    pandas_vars.add(outs[h])
                else:
                    lines.append(f"{outs[h]} = pl.from_pandas({pdf_outs[h]}){suffix}")
            node_outputs[node_id] = outs

        def emit_transformation(idx: int, node_id: str, node_type: str, config: dict[str, Any]) -> None:
            transformation = get_transformation(node_type)
            handles = output_handles(node_type)
            if transformation.emits_pandas_code:
                # The node's to_polars_code is actually pandas (scikit-learn). Bridge
                # it: hand it pandas frames and lift the pandas results back to polars
                # so the surrounding (lazy or eager) polars plan is unaffected.
                emit_pandas_bridge(idx, node_id, transformation, incoming[node_id], handles, config)
                return
            input_vars = collect_input_vars(incoming[node_id], node_outputs)
            # On linear chains, write the result back into the input's (now dead)
            # variable instead of minting a new df_N. When reuse applies the node
            # has exactly one output handle, so out_var is called once.
            reuse = reusable_output_var(idx, incoming[node_id], node_outputs, len(handles), last_use)
            if reuse is not None:
                dels.cancel(idx, reuse)

            def out_var() -> str:
                return reuse if reuse is not None else next_var()

            # Polars-dialect nodes may need header imports too (e.g. warn-mode
            # asserts need `import warnings`); the bridge path above collects
            # its own. polars_imports, not imports: a node's pandas code may
            # need e.g. numpy where its polars code doesn't.
            add_imports(transformation.polars_imports(config))
            helpers.update(dict.fromkeys(transformation.polars_helpers(config)))
            if lazy and not transformation.polars_lazy_safe_for(config):
                # No lazy equivalent: collect the inputs, run the op eagerly, and
                # re-enter the lazy plan so downstream nodes stay optimized.
                lines.append(f"# {node_type} has no lazy equivalent — materialize here")
                collected: dict[str, str] = {}
                eager_inputs: dict[str, str] = {}
                for handle, lv in input_vars.items():
                    if lv not in collected:
                        etmp = next_eager()
                        lines.append(f"{etmp} = {lv}.collect()")
                        collected[lv] = etmp
                    eager_inputs[handle] = collected[lv]
                eager_outs = {h: next_eager() for h in handles}
                lines.append(transformation.to_polars_code(eager_inputs, eager_outs, config))
                outs: dict[str, str] = {}
                for h in handles:
                    v = out_var()
                    lines.append(f"{v} = {eager_outs[h]}.lazy()")
                    outs[h] = v
                node_outputs[node_id] = outs
            else:
                outs = {h: out_var() for h in handles}
                node_outputs[node_id] = outs
                lines.append(strip_self_assign(transformation.to_polars_code(input_vars, outs, config)))

        for idx, node_id in enumerate(order):
            node = nodes_by_id[node_id]
            node_type = node["type"]
            config: dict[str, Any] = node.get("data", {}).get("config", {})

            if node_type == SQL_INPUT_TYPE:
                eng = engine_for(config.get("connection_id", ""))
                if config.get("mode") == "query":
                    var = next_var()
                    query = config.get("query", "")
                    read = f"pl.read_database({query!r}, {eng}.connect())"
                    lines.append(f"{var} = {read}.lazy()" if lazy else f"{var} = {read}")
                else:
                    table = config.get("table")
                    # Name after the table, minus any schema prefix (public.orders
                    # -> df_orders); a parameterized table (CodeRef) falls back.
                    hint = table.rsplit(".", 1)[-1] if isinstance(table, str) else None
                    var = input_var(hint)
                    add_imports(["from sqlalchemy import MetaData as _MetaData, Table as _Table, select as _select"])
                    lines.append(f"with {eng}.connect() as _connection:")
                    lines.append(f"    _table = _Table({table or ''!r}, _MetaData(), autoload_with=_connection)")
                    read = "pl.read_database(_select(_table), _connection)"
                    lines.append(f"    {var} = {read}.lazy()" if lazy else f"    {var} = {read}")
                node_outputs[node_id] = {"out": var}
            elif node_type == SQL_OUTPUT_TYPE:
                frame = sink_frame(incoming[node_id][0], idx)
                eng = engine_for(config.get("connection_id", ""))
                if_exists = config.get("if_exists", "replace")
                lines.append(
                    f"{frame}.write_database({config.get('table', '')!r}, "
                    f"connection={eng}, if_table_exists={if_exists!r})"
                )
            elif node_type == FILE_INPUT_TYPE and input_source_type(node_type, config) == "text":
                name_hint = dataset_paths.get(config.get("dataset_id", ""))
                path = name_hint or placeholder_input_path("text")
                var = input_var(name_hint)
                node_outputs[node_id] = {"out": var}
                suffix = ".lazy()" if lazy else ""
                lines.append(f"with open({path!r}, encoding='utf-8') as _f:")
                lines.append(f'    {var} = pl.DataFrame({{"text": _f.read().splitlines()}}){suffix}')
            elif node_type == STORAGE_INPUT_TYPE:
                # Cloud storage isn't reproduced in the portable script: read the
                # object by its file name, tell the user to fetch it first.
                source_type = config.get("format") or "csv"
                remote = config.get("path") or ""
                if isinstance(remote, str):
                    name_hint = remote.split("/")[-1].split("\\")[-1] or None
                    path = name_hint or placeholder_input_path(source_type)
                else:  # parameterized path (CodeRef): !r renders the variable
                    name_hint, path = None, remote
                var = input_var(name_hint)
                node_outputs[node_id] = {"out": var}
                lines.append(f"# {node_type}: download {remote or path!r} from your storage connection first")
                storage_dialect = config_parse_options(config, source_type)
                storage_dialect_kwargs = polars_dialect_kwargs(source_type, storage_dialect)
                suffix = ".lazy()" if lazy else ""
                if dialect_needs_decode(source_type, storage_dialect):
                    lines.extend(_decoded_csv_read_lines(var, path, source_type, storage_dialect, lazy))
                elif source_type == "text":
                    lines.append(f"with open({path!r}, encoding='utf-8') as _f:")
                    lines.append(f'    {var} = pl.DataFrame({{"text": _f.read().splitlines()}}){suffix}')
                elif lazy and source_type in _INPUT_SCAN_BY_FORMAT:
                    sep = ', separator="\\t"' if source_type == "tsv" else ""
                    lines.append(f"{var} = {_INPUT_SCAN_BY_FORMAT[source_type]}({path!r}{sep}{storage_dialect_kwargs})")
                else:
                    read = _INPUT_READ_BY_FORMAT.get(source_type, "pl.read_csv")
                    extra = ', separator="\\t"' if source_type == "tsv" else ""
                    if source_type == "excel":
                        extra = ', engine="openpyxl"'
                    lines.append(f"{var} = {read}({path!r}{extra}{storage_dialect_kwargs}){suffix}")
            elif node_type == FILE_INPUT_TYPE:
                source_type = input_source_type(node_type, config)
                # Semantic names only for resolved datasets — a placeholder's
                # "input.csv" stem says nothing about the data.
                name_hint = dataset_paths.get(config.get("dataset_id", ""))
                path = name_hint or placeholder_input_path(source_type)
                var = input_var(name_hint)
                node_outputs[node_id] = {"out": var}
                dialect = (dataset_parse_options or {}).get(config.get("dataset_id", ""))
                dialect_kwargs = polars_dialect_kwargs(source_type, dialect)
                # repr() the path so Windows backslashes / spaces / quotes stay valid.
                if dialect is not None and dialect_needs_decode(source_type, dialect):
                    lines.extend(_decoded_csv_read_lines(var, path, source_type, dialect, lazy))
                else:
                    read = _INPUT_READ_BY_FORMAT.get(source_type, "pl.read_csv")
                    scan = _INPUT_SCAN_BY_FORMAT.get(source_type)
                    # Excel reads via openpyxl to match the engine and Ciaren's
                    # shipped deps (no fastexcel needed).
                    extra = ', engine="openpyxl"' if source_type == "excel" else ""
                    extra += (', separator="\\t"' if source_type == "tsv" else "") + dialect_kwargs
                    if lazy and scan is not None:
                        lines.append(f"{var} = {scan}({path!r}{extra})")
                    else:
                        suffix = ".lazy()" if lazy else ""
                        lines.append(f"{var} = {read}({path!r}{extra}){suffix}")
            elif node_type == FILE_OUTPUT_TYPE:
                frame = sink_frame(incoming[node_id][0], idx)
                method, kwargs, suffix = _FILE_OUTPUT_WRITE_PL[output_source_type(node_type, config)]
                out_path = file_output_path(config, suffix)
                args = f"{out_path!r}" + (f", {kwargs}" if kwargs else "")
                if method == "write_excel":
                    add_imports(
                        [
                            "from builtins import str as _str",
                            "from pathlib import Path as _Path",
                            "from xlsxwriter import Workbook as _Workbook",
                        ]
                    )
                    lines.extend(excel_write_lines(frame, out_path, polars=True))
                else:
                    lines.append(f"{frame}.{method}({args})")
            elif node_type == STORAGE_OUTPUT_TYPE:
                # Cloud storage isn't reproduced in the portable script.
                src_var = source_var(incoming[node_id][0])
                lines.append(f"# {node_type}: write {src_var} to your configured storage target")
            else:
                emit_transformation(idx, node_id, node_type, config)

            dels.schedule(node_id, node_outputs.get(node_id, {}))
            lines.extend(dels.flush(idx))

        header = [*base_header, *ordered_imports(extra_imports)]
        assert_params_do_not_shadow_imports(header, parameter_lines or [])
        prelude = [*parameter_lines, ""] if parameter_lines else []
        helper_lines = [line for helper in helpers for line in (helper, "")]
        script_body = insert_paragraph_breaks(fuse_method_chains(lines))
        return "\n".join([*header, "", *prelude, *helper_lines, *script_body]) + "\n"
