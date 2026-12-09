# SPDX-License-Identifier: AGPL-3.0-only
"""Readability features of the exported scripts, and the I/O-node gaps found
alongside them.

1. **Naming** — input frames are named after their dataset file / SQL table
   (``df_sales = pd.read_csv('sales.csv')``) with sanitization, duplicate
   suffixes, and flow-parameter reservation; unusable stems fall back to the
   numbered ``df_N`` sequence.
2. **Paragraphs** — blank lines around parenthesized fluent chains, so a script
   reads as reads / transform blocks / writes.
3. **Storage nodes** — ``storageInput`` / ``storageOutput`` export a guided
   placeholder in both dialects instead of crashing the whole export.
4. **Sinks** — an unnamed File Output defaults to a filename matching its format,
   and a lazy fan-out to several sinks collects the plan once, not per sink.
5. **ML flows** — split outputs, the model and its predictions are named by
   meaning (``df_train``, ``model``, ``df_predictions``), preprocessing is one
   ColumnTransformer literal, and the polars bridge converts to pandas once.
"""

import os
import subprocess
import sys
from pathlib import Path

import openpyxl
import pandas as pd
import pytest

from app.connectors.local_storage import LocalStorageConnector
from app.connectors.storage_base import StorageSpec
from app.engine.backends import get_engine
from app.engine.codegen import CodeGenerator
from app.engine.codegen_common import frame_var_name, insert_paragraph_breaks
from app.engine.polars_codegen import PolarsCodeGenerator


def _input_export_script(node_type: str, dialect: str, filename: str, fmt: str = "text") -> str:
    config = {"dataset_id": "d", "format": fmt}
    if node_type == "storageInput":
        config = {"connection_id": "c", "path": f"remote/{filename}", "format": fmt}
    graph = {
        "nodes": [
            {"id": "in", "type": node_type, "data": {"config": config}},
            {"id": "out", "type": "fileOutput", "data": {"config": {"format": "parquet", "path": "result.parquet"}}},
        ],
        "edges": [{"id": "e", "source": "in", "target": "out"}],
    }
    if dialect == "pandas":
        return CodeGenerator().generate(graph, {"d": filename})
    return PolarsCodeGenerator().generate(graph, {"d": filename}, lazy=dialect == "lazy")


def _run_text_export(tmp_path: Path, code: str) -> subprocess.CompletedProcess[str]:
    script = tmp_path / "export.py"
    script.write_text(code, encoding="utf-8")
    # Windows normally defaults to a legacy locale encoding. Do not let the
    # test runner's UTF-8 mode hide an export that omits its encoding.
    return subprocess.run(
        [sys.executable, "-X", "utf8=0", str(script)],
        cwd=tmp_path,
        env=os.environ | {"PYTHONUTF8": "0", "PYTHONIOENCODING": "utf-8"},
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=20,
    )


@pytest.mark.parametrize("node_type", ["fileInput", "storageInput"])
@pytest.mark.parametrize("dialect", ["pandas", "polars", "lazy"])
@pytest.mark.parametrize(
    "payload",
    [b"", 'alpha,quoted\r\n\r\ncafé\t"中"\nlast'.encode("utf-8"), '\r\n  café\t"中"  \r\n\r\n'.encode("utf-8")],
)
def test_text_input_export_reads_utf8_lines(tmp_path: Path, node_type: str, dialect: str, payload: bytes) -> None:
    source = tmp_path / "café's notes.txt"
    source.write_bytes(payload)
    code = _input_export_script(node_type, dialect, source.name)
    result = _run_text_export(tmp_path, code)
    assert result.returncode == 0, result.stderr
    exported = pd.read_parquet(tmp_path / "result.parquet")
    expected = payload.decode("utf-8").splitlines()
    engine = get_engine("pandas" if dialect == "pandas" else "polars")
    runtime = engine.to_pandas(engine.read(str(source), "text"))
    assert exported.to_dict("list") == runtime.to_dict("list") == {"text": expected}
    assert source.read_bytes() == payload


@pytest.mark.parametrize("node_type", ["fileInput", "storageInput"])
@pytest.mark.parametrize("dialect", ["pandas", "polars", "lazy"])
@pytest.mark.parametrize("failure", ["missing", "invalid_utf8"])
def test_text_input_export_preserves_read_failures(tmp_path: Path, node_type: str, dialect: str, failure: str) -> None:
    source = tmp_path / "source.txt"
    if failure == "invalid_utf8":
        source.write_bytes(b"\xff")
    result = _run_text_export(tmp_path, _input_export_script(node_type, dialect, source.name))
    expected_error = "UnicodeDecodeError" if failure == "invalid_utf8" else "FileNotFoundError"
    assert result.returncode != 0 and expected_error in result.stderr, result.stderr
    assert not (tmp_path / "result.parquet").exists()


# Text cells hold codes (zip codes, IDs) and must stay text; "code" is a number
# that only *displays* as 02134 through its cell format and stays a number. A
# column mixing text and number cells becomes text, so it keeps one type. Text
# such as "NA" (Namibia's country code) or "N/A" is data, not a missing value.
_TEXT_CODE_COLUMNS = {
    "zip": ["02134", "10001"],
    "code": [2134, 10001],
    "mixed": ["007", "5"],
    "amount": [1.5, 2.0],
    "country": ["NA", "US"],
    "score": ["1", "N/A"],
}


def _write_text_code_workbook(path: Path) -> None:
    book = openpyxl.Workbook()
    sheet = book.active
    assert sheet is not None
    sheet.append(list(_TEXT_CODE_COLUMNS))
    sheet.append(["02134", 2134, "007", 1.5, "NA", 1])
    sheet.append(["10001", 10001, 5, 2.0, "US", "N/A"])
    for cell in sheet["B"][1:]:
        cell.number_format = "00000"
    book.save(path)


@pytest.mark.parametrize("node_type", ["fileInput", "storageInput"])
@pytest.mark.parametrize("dialect", ["pandas", "polars", "lazy"])
def test_excel_text_cells_stay_text_in_export_and_runtime(tmp_path: Path, node_type: str, dialect: str) -> None:
    source = tmp_path / "codes.xlsx"
    _write_text_code_workbook(source)
    result = _run_text_export(tmp_path, _input_export_script(node_type, dialect, source.name, fmt="excel"))
    assert result.returncode == 0, result.stderr
    exported = pd.read_parquet(tmp_path / "result.parquet")
    if node_type == "storageInput":
        spec = StorageSpec(provider="local", bucket=str(tmp_path))
        runtime = LocalStorageConnector().read_file(spec, source.name, "excel")
    else:
        engine = get_engine("pandas" if dialect == "pandas" else "polars")
        runtime = engine.to_pandas(engine.read(str(source), "excel"))
    assert exported.to_dict("list") == runtime.to_dict("list") == _TEXT_CODE_COLUMNS


# --- unit: frame_var_name ------------------------------------------------------


def test_stem_is_lowercased_and_sanitized() -> None:
    assert frame_var_name("Sales 2024 (final).csv", set()) == "df_sales_2024_final"


def test_directories_and_extension_are_stripped() -> None:
    assert frame_var_name("exports/monthly/orders.parquet", set()) == "df_orders"
    assert frame_var_name("exports\\monthly\\orders.parquet", set()) == "df_orders"


def test_table_name_without_extension_works() -> None:
    assert frame_var_name("customers", set()) == "df_customers"


def test_all_digit_stem_falls_back() -> None:
    # df_2024 would collide with the numbered df_N namespace.
    assert frame_var_name("2024.csv", set()) is None


def test_empty_and_overlong_stems_fall_back() -> None:
    assert frame_var_name("", set()) is None
    assert frame_var_name("???.csv", set()) is None
    assert frame_var_name("a" * 31 + ".csv", set()) is None


def test_duplicates_get_numeric_suffix() -> None:
    taken: set[str] = set()
    assert frame_var_name("sales.csv", taken) == "df_sales"
    assert frame_var_name("sales.csv", taken) == "df_sales_2"
    assert frame_var_name("sales.csv", taken) == "df_sales_3"


def test_taken_names_are_respected() -> None:
    # A flow parameter named df_sales must not be clobbered by the input read.
    assert frame_var_name("sales.csv", {"df_sales"}) == "df_sales_2"


def test_non_string_hint_falls_back() -> None:
    # A parameterized config holds a CodeRef, not a string (audit finding: this
    # used to raise and silently drop the parameter prelude from the export).
    from app.engine.codegen_params import CodeRef

    assert frame_var_name(CodeRef("tbl"), set()) is None
    assert frame_var_name(42, set()) is None


def test_df_prefixed_stem_is_not_double_prefixed() -> None:
    assert frame_var_name("df_sales.csv", set()) == "df_sales"


# --- unit: insert_paragraph_breaks ----------------------------------------------


def test_blank_lines_wrap_parenthesized_chains() -> None:
    lines = [
        "df_a = pd.read_csv('a.csv')",
        "df_1 = (",
        "    df_a.dropna()",
        "    .head(5)",
        ")",
        "df_1.to_csv('out.csv', index=False)",
    ]
    assert insert_paragraph_breaks(lines) == [
        "df_a = pd.read_csv('a.csv')",
        "",
        "df_1 = (",
        "    df_a.dropna()",
        "    .head(5)",
        ")",
        "",
        "df_1.to_csv('out.csv', index=False)",
    ]


def test_adjacent_chains_get_single_separator_and_no_trailing_blank() -> None:
    lines = ["df_1 = (", "    x.a()", "    .b()", ")", "df_2 = (", "    y.c()", "    .d()", ")"]
    out = insert_paragraph_breaks(lines)
    assert out.count("") == 1  # one blank between the chains, none at the edges
    assert out[0] == "df_1 = (" and out[-1] == ")"


def test_short_scripts_are_untouched() -> None:
    lines = ["df_a = pd.read_csv('a.csv')", "df_a = df_a.dropna()", "df_a.to_csv('out.csv', index=False)"]
    assert insert_paragraph_breaks(list(lines)) == lines


# --- driver: semantic input names -----------------------------------------------


def _linear_graph(dataset_id: str = "d") -> dict:
    return {
        "nodes": [
            {"id": "in", "type": "fileInput", "data": {"config": {"dataset_id": dataset_id}}},
            {"id": "drop", "type": "dropNulls", "data": {"config": {}}},
            {"id": "out", "type": "fileOutput", "data": {"config": {"path": "out.csv"}}},
        ],
        "edges": [
            {"id": "e1", "source": "in", "target": "drop"},
            {"id": "e2", "source": "drop", "target": "out"},
        ],
    }


def test_input_variable_named_after_dataset() -> None:
    for code, read in (
        (CodeGenerator().generate(_linear_graph(), {"d": "sales.csv"}), "pd.read_csv"),
        (PolarsCodeGenerator().generate(_linear_graph(), {"d": "sales.csv"}), "pl.read_csv"),
    ):
        assert f"df_sales = {read}('sales.csv')" in code
        assert "df_1" not in code


def test_unresolved_dataset_keeps_numbered_variable() -> None:
    # A placeholder's "input.csv" stem says nothing about the data.
    code = CodeGenerator().generate(_linear_graph(), {})
    assert "df_1 = pd.read_csv('input.csv')" in code


def test_parameter_prelude_reserves_the_name() -> None:
    code = CodeGenerator().generate(
        _linear_graph(),
        {"d": "sales.csv"},
        parameter_lines=["df_sales = 10"],
    )
    assert "df_sales_2 = pd.read_csv('sales.csv')" in code


def test_two_datasets_with_same_stem_stay_distinct() -> None:
    graph = {
        "nodes": [
            {"id": "a", "type": "fileInput", "data": {"config": {"dataset_id": "d1"}}},
            {"id": "b", "type": "fileInput", "data": {"config": {"dataset_id": "d2"}}},
            {"id": "cat", "type": "concatRows", "data": {"config": {}}},
            {"id": "out", "type": "fileOutput", "data": {"config": {"path": "out.csv"}}},
        ],
        "edges": [
            {"id": "e1", "source": "a", "target": "cat"},
            {"id": "e2", "source": "b", "target": "cat"},
            {"id": "e3", "source": "cat", "target": "out"},
        ],
    }
    code = CodeGenerator().generate(graph, {"d1": "sales.csv", "d2": "archive/sales.csv"})
    assert "df_sales = " in code and "df_sales_2 = " in code


def _sql_graph(table: str) -> dict:
    return {
        "nodes": [
            {"id": "in", "type": "sqlInput", "data": {"config": {"connection_id": "c", "table": table}}},
            {"id": "out", "type": "fileOutput", "data": {"config": {"path": "out.csv"}}},
        ],
        "edges": [{"id": "e1", "source": "in", "target": "out"}],
    }


_CONNS = {"c": {"provider": "sqlite", "database": "db.sqlite"}}


@pytest.mark.parametrize("dialect", ["pandas", "polars", "polars-lazy"])
@pytest.mark.parametrize("parameterized", [False, True])
def test_export_sql_table_is_a_literal_identifier(tmp_path, dialect, parameterized):
    from sqlalchemy import Column, Integer, MetaData, Table, create_engine

    from app.engine.codegen_params import parameter_block_lines, substitute_for_codegen

    database = tmp_path / "fixture.sqlite"
    engine = create_engine(f"sqlite:///{database}")
    table_name = "orders UNION SELECT value FROM hidden"
    metadata = MetaData()
    tables = [Table(name, metadata, Column("value", Integer)) for name in ("orders", "hidden", table_name)]
    metadata.create_all(engine)
    with engine.begin() as connection:
        for table, value in zip(tables, (1, 2, 99), strict=True):
            connection.execute(table.insert(), {"value": value})
    engine.dispose()
    graph = _sql_graph("{{ table_name }}" if parameterized else table_name)
    output = tmp_path / "result.csv"
    graph["nodes"][-1]["data"]["config"]["path"] = str(output)
    graph["parameters"] = [
        {"name": name, "type": "string", "default": "reserved label"} for name in ("Table", "MetaData", "select")
    ]
    if parameterized:
        graph["parameters"].append({"name": "table_name", "type": "string", "default": table_name})
    parameters = parameter_block_lines(graph)
    connections = {"c": {"provider": "sqlite", "database": str(database)}}
    graph = substitute_for_codegen(graph)
    if dialect == "pandas":
        code = CodeGenerator().generate(graph, {}, connections, parameter_lines=parameters)
    else:
        code = PolarsCodeGenerator().generate(
            graph, {}, connections, parameter_lines=parameters, lazy=dialect == "polars-lazy"
        )
    exec(code, {})  # noqa: S102
    pd.testing.assert_frame_equal(pd.read_csv(output), pd.DataFrame({"value": [99]}))


def test_sql_table_read_uses_table_name() -> None:
    pandas_code = CodeGenerator().generate(_sql_graph("orders"), {}, _CONNS)
    assert "df_orders = pd.read_sql_table('orders', _engine_1)" in pandas_code
    polars_code = PolarsCodeGenerator().generate(_sql_graph("orders"), {}, _CONNS)
    assert "_Table('orders', _MetaData(), autoload_with=_connection)" in polars_code
    assert "df_orders = pl.read_database(_select(_table), _connection)" in polars_code


def test_schema_qualified_table_names_after_the_table() -> None:
    # public.orders must not become df_public (and collide across the schema).
    code = CodeGenerator().generate(_sql_graph("public.orders"), {}, _CONNS)
    assert "df_orders = pd.read_sql_table('public.orders', _engine_1)" in code


def test_parameterized_sql_table_keeps_parameter_prelude() -> None:
    """Audit regression: a CodeRef table crashed frame_var_name, and the export
    service silently fell back to inlined defaults with no parameter block."""
    from app.engine.codegen_params import parameter_block_lines, substitute_for_codegen

    graph = _sql_graph("{{ tbl }}")
    graph["parameters"] = [{"name": "tbl", "type": "string", "default": "orders"}]
    params = parameter_block_lines(graph)
    code_graph = substitute_for_codegen(graph)
    pandas_code = CodeGenerator().generate(code_graph, {}, _CONNS, parameter_lines=params)
    assert "tbl = 'orders'" in pandas_code
    assert "df_1 = pd.read_sql_table(tbl, _engine_1)" in pandas_code
    compile(pandas_code, "<param-sql>", "exec")
    polars_code = PolarsCodeGenerator().generate(code_graph, {}, _CONNS, parameter_lines=params)
    assert "_Table(tbl, _MetaData(), autoload_with=_connection)" in polars_code
    compile(polars_code, "<param-sql-polars>", "exec")


def test_parameterized_storage_path_keeps_parameter_prelude() -> None:
    from app.engine.codegen_params import parameter_block_lines, substitute_for_codegen

    graph = {
        "nodes": [
            {
                "id": "a",
                "type": "storageInput",
                "data": {"config": {"connection_id": "c", "path": "{{ obj }}", "format": "parquet"}},
            },
            {"id": "out", "type": "fileOutput", "data": {"config": {"path": "out.csv"}}},
        ],
        "edges": [{"id": "e1", "source": "a", "target": "out"}],
        "parameters": [{"name": "obj", "type": "string", "default": "exports/sales.parquet"}],
    }
    params = parameter_block_lines(graph)
    code_graph = substitute_for_codegen(graph)
    for code in (
        CodeGenerator().generate(code_graph, {}, parameter_lines=params),
        PolarsCodeGenerator().generate(code_graph, {}, parameter_lines=params),
    ):
        assert "obj = 'exports/sales.parquet'" in code
        assert "(obj)" in code  # the read takes the parameter variable
        compile(code, "<param-storage>", "exec")


def test_semantic_named_chain_still_fuses_and_runs(tmp_path: Path) -> None:
    graph = _linear_graph()
    graph["nodes"].insert(2, {"id": "lim", "type": "limitRows", "data": {"config": {"n": 2}}})
    graph["edges"] = [
        {"id": "e1", "source": "in", "target": "drop"},
        {"id": "e2", "source": "drop", "target": "lim"},
        {"id": "e3", "source": "lim", "target": "out"},
    ]
    (tmp_path / "people.csv").write_text("name,age\nAlice,30\nBob,\nCarol,25\n")
    for code in (
        CodeGenerator().generate(graph, {"d": "people.csv"}),
        PolarsCodeGenerator().generate(graph, {"d": "people.csv"}, lazy=True),
    ):
        assert "df_people = df_people." in code  # reuse + fusion on the semantic name
        out = _run(code, tmp_path)
        assert list(out["name"]) == ["Alice", "Carol"]


# --- driver: storage nodes -------------------------------------------------------


def _storage_graph() -> dict:
    return {
        "nodes": [
            {
                "id": "a",
                "type": "storageInput",
                "data": {"config": {"connection_id": "c", "path": "exports/sales.parquet", "format": "parquet"}},
            },
            {"id": "b", "type": "limitRows", "data": {"config": {"n": 5}}},
            {
                "id": "c",
                "type": "storageOutput",
                "data": {"config": {"connection_id": "c", "path": "out.parquet"}},
            },
        ],
        "edges": [
            {"id": "e1", "source": "a", "target": "b"},
            {"id": "e2", "source": "b", "target": "c"},
        ],
    }


def test_storage_nodes_export_guided_placeholders() -> None:
    """Regression: storageInput used to raise KeyError in both generators,
    failing the whole export of any flow touching object storage."""
    pandas_code = CodeGenerator().generate(_storage_graph(), {})
    assert "# storageInput: download 'exports/sales.parquet' from your storage connection first" in pandas_code
    assert "df_sales = pd.read_parquet('sales.parquet')" in pandas_code
    assert "# storageOutput: write df_sales to your configured storage target" in pandas_code
    compile(pandas_code, "<storage-pandas>", "exec")

    eager = PolarsCodeGenerator().generate(_storage_graph(), {})
    assert "df_sales = pl.read_parquet('sales.parquet')" in eager
    lazy = PolarsCodeGenerator().generate(_storage_graph(), {}, lazy=True)
    assert "df_sales = pl.scan_parquet('sales.parquet')" in lazy
    for code in (eager, lazy):
        assert "# storageOutput: write df_sales to your configured storage target" in code
        compile(code, "<storage-polars>", "exec")


# --- driver: sink defaults and lazy collect-once ----------------------------------


def test_unnamed_file_outputs_default_to_matching_extension() -> None:
    for fmt, expected in (("excel", "output.xlsx"), ("parquet", "output.parquet")):
        graph = _linear_graph()
        graph["nodes"][2] = {"id": "out", "type": "fileOutput", "data": {"config": {"format": fmt}}}
        for code in (
            CodeGenerator().generate(graph, {}),
            PolarsCodeGenerator().generate(graph, {}),
        ):
            assert repr(expected) in code, f"{fmt}: expected {expected!r} in:\n{code}"
            assert "'output.csv'" not in code


@pytest.mark.parametrize("dialect", ["pandas", "polars", "lazy"])
def test_excel_exports_preserve_literal_strings(tmp_path, dialect):
    from openpyxl import load_workbook

    values = ["=1+1", "{=1+1}", "https://example.invalid/data"]
    source = tmp_path / "source.csv"
    pd.DataFrame({"=header": values, "number": [1, 2, 3]}).to_csv(source, index=False)
    graph = {
        "nodes": [
            {"id": "in", "type": "fileInput", "data": {"config": {"dataset_id": "d"}}},
            {
                "id": "out",
                "type": "fileOutput",
                "data": {"config": {"format": "excel", "path": "out.xlsx" if dialect == "pandas" else "out"}},
            },
        ],
        "edges": [{"id": "e", "source": "in", "target": "out"}],
    }
    code = (
        CodeGenerator().generate(graph, {"d": source.name}, parameter_lines=["str = 42", "Workbook = 42", "Path = 42"])
        if dialect == "pandas"
        else PolarsCodeGenerator().generate(
            graph,
            {"d": source.name},
            lazy=dialect == "lazy",
            parameter_lines=["str = 42", "Workbook = 42", "Path = 42"],
        )
    )
    # Completed sinks must release their in-memory workbook representations.
    code += (
        "\nimport xlsxwriter as _xw\n"
        "from xlsxwriter.worksheet import Worksheet as _Worksheet\n"
        "assert not any(isinstance(value, (_xw.Workbook, _Worksheet)) for value in globals().values())\n"
    )
    result = _run_text_export(tmp_path, code)
    assert result.returncode == 0, result.stderr
    workbook = load_workbook(tmp_path / "out.xlsx", data_only=False)
    try:
        sheet = workbook.active
        for row, expected in enumerate(["=header", *values], start=1):
            cell = sheet.cell(row, 1)
            assert cell.value == expected
            assert cell.data_type == "s"
            assert cell.hyperlink is None
        assert sheet["B2"].value == 1
    finally:
        workbook.close()


@pytest.mark.parametrize("writer", ["runtime", "polars", "lazy"])
def test_failed_polars_excel_write_preserves_existing_file(tmp_path, writer):
    frame = pd.DataFrame({"at": pd.to_datetime(["2026-01-02"], utc=True)})
    destination = tmp_path / "out.xlsx"
    previous = b"previous workbook bytes"
    destination.write_bytes(previous)
    if writer == "runtime":
        engine = get_engine("polars")
        with pytest.raises(TypeError, match="timezone"):
            engine.write(engine.from_pandas(frame), str(destination), "excel")
    else:
        source = tmp_path / "source.parquet"
        frame.to_parquet(source, index=False)
        graph = {
            "nodes": [
                {"id": "in", "type": "fileInput", "data": {"config": {"dataset_id": "d", "format": "parquet"}}},
                {"id": "out", "type": "fileOutput", "data": {"config": {"format": "excel", "path": "out.xlsx"}}},
            ],
            "edges": [{"id": "e", "source": "in", "target": "out"}],
        }
        code = PolarsCodeGenerator().generate(graph, {"d": source.name}, lazy=writer == "lazy")
        result = _run_text_export(tmp_path, code)
        assert result.returncode != 0
        assert "timezone" in result.stderr
    assert destination.read_bytes() == previous


def _multi_sink_graph() -> dict:
    return {
        "nodes": [
            {"id": "in", "type": "fileInput", "data": {"config": {"dataset_id": "d"}}},
            {"id": "drop", "type": "dropNulls", "data": {"config": {}}},
            {"id": "o1", "type": "fileOutput", "data": {"config": {"path": "a.csv"}}},
            {"id": "o2", "type": "fileOutput", "data": {"config": {"path": "b.csv"}}},
        ],
        "edges": [
            {"id": "e1", "source": "in", "target": "drop"},
            {"id": "e2", "source": "drop", "target": "o1"},
            {"id": "e3", "source": "drop", "target": "o2"},
        ],
    }


def test_lazy_fanout_to_sinks_collects_once(tmp_path: Path) -> None:
    code = PolarsCodeGenerator().generate(_multi_sink_graph(), {"d": "people.csv"}, lazy=True)
    # One collect for two writes — never one per sink.
    assert code.count(".collect()") == 1
    assert "df_people.write_csv('a.csv')" in code
    assert "df_people.write_csv('b.csv')" in code
    (tmp_path / "people.csv").write_text("name,age\nAlice,30\nBob,\n")
    _run(code, tmp_path, out_name="a.csv")
    assert len(pd.read_csv(tmp_path / "b.csv")) == 1


def test_lazy_single_sink_collects_inline(tmp_path: Path) -> None:
    code = PolarsCodeGenerator().generate(_linear_graph(), {"d": "people.csv"}, lazy=True)
    assert code.count(".collect()") == 1
    (tmp_path / "people.csv").write_text("name,age\nAlice,30\nBob,\n")
    out = _run(code, tmp_path)
    assert list(out["name"]) == ["Alice"]


# --- ML flows: meaningful names, declarative preprocessing, no bridge churn -------


def _ml_graph(parameters: list[str] | None = None) -> dict:
    """input -> filter -> split -> train (train) / predict (test + model) -> output."""
    return {
        "nodes": [
            {"id": "in", "type": "fileInput", "data": {"config": {"dataset_id": "d"}}},
            {"id": "f", "type": "filterRows", "data": {"config": {"column": "price", "operator": ">", "value": 0}}},
            {"id": "sp", "type": "trainTestSplit", "data": {"config": {"test_size": 0.25, "seed": 42}}},
            {
                "id": "tr",
                "type": "mlTrainRegressor",
                "data": {
                    "config": {
                        "model_type": "random_forest_regressor",
                        "target_column": "price",
                        "feature_columns": ["sqft", "rooms", "city"],
                        "seed": 42,
                    }
                },
            },
            {"id": "pr", "type": "mlPredict", "data": {"config": {"output_column": "predicted_price"}}},
            {"id": "out", "type": "fileOutput", "data": {"config": {"path": "out.csv"}}},
        ],
        "edges": [
            {"id": "e1", "source": "in", "target": "f"},
            {"id": "e2", "source": "f", "target": "sp"},
            {"id": "e3", "source": "sp", "target": "tr", "sourceHandle": "train"},
            {"id": "e4", "source": "sp", "target": "pr", "sourceHandle": "test"},
            {"id": "e5", "source": "tr", "target": "pr", "sourceHandle": "model", "targetHandle": "model"},
            {"id": "e6", "source": "pr", "target": "out"},
        ],
    }


def _ml_export(dialect: str, parameter_lines: list[str] | None = None) -> str:
    if dialect == "pandas":
        return CodeGenerator().generate(_ml_graph(), {"d": "listings.csv"}, parameter_lines=parameter_lines)
    return PolarsCodeGenerator().generate(
        _ml_graph(), {"d": "listings.csv"}, lazy=dialect == "lazy", parameter_lines=parameter_lines
    )


def _write_listings(tmp_path: Path) -> None:
    rows = ["sqft,rooms,city,price"]
    for i in range(60):
        sqft = "" if i % 9 == 0 else str(400 + 37 * i)
        rows.append(f"{sqft},{1 + i % 5},{'abc'[i % 3]},{0 if i % 10 == 0 else 1000 + 150 * i}")
    (tmp_path / "listings.csv").write_text("\n".join(rows) + "\n")


@pytest.mark.parametrize("dialect", ["pandas", "polars", "lazy"])
def test_ml_export_names_frames_and_model_by_meaning(tmp_path: Path, dialect: str) -> None:
    code = _ml_export(dialect)
    lines = code.splitlines()
    split_src = "df_listings" if dialect == "pandas" else "df_listings_pd"
    assert f"df_train, df_test = train_test_split({split_src}, test_size=0.25, random_state=42)" in lines
    assert "features = ['sqft', 'rooms', 'city']" in lines
    assert "model = Pipeline([" in lines
    assert "model.fit(df_train[features], df_train['price'])" in lines
    # The in-script model's features are known: no generic getattr alignment.
    pred_dst = "df_predictions" if dialect == "pandas" else "df_predictions_pd"
    assert f"{pred_dst}['predicted_price'] = model.predict(df_test[features])" in lines
    assert "feature_names_in_" not in code
    # Declarative preprocessing: one ColumnTransformer literal, no if-append blocks.
    assert "_preprocessor = ColumnTransformer([" in lines
    assert "if _numeric" not in code and "_transformers" not in code
    assert max(len(line) for line in lines) <= 88
    assert "_eager_" not in code and "df_1" not in code
    _write_listings(tmp_path)
    out = _run(code, tmp_path)
    assert out["predicted_price"].notna().all()


@pytest.mark.parametrize("lazy", [False, True])
def test_polars_ml_export_bridges_to_pandas_once(lazy: bool) -> None:
    code = _ml_export("lazy" if lazy else "polars")
    # Split outputs feed only pandas-bodied nodes: they stay pandas instead of
    # round-tripping through polars. Polars returns only for the File Output.
    to_pandas = "df_listings.collect().to_pandas()" if lazy else "df_listings.to_pandas()"
    assert f"df_listings_pd = {to_pandas}" in code.splitlines()
    assert code.count("to_pandas()") == 1
    assert code.count("pl.from_pandas(") == 1
    lift = "df_predictions = pl.from_pandas(df_predictions_pd)" + (".lazy()" if lazy else "")
    assert lift in code.splitlines()


@pytest.mark.parametrize("dialect", ["pandas", "polars", "lazy"])
def test_ml_export_names_yield_to_flow_parameters(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, dialect: str
) -> None:
    params = {"model": 1, "features": 2, "df_train": 3, "df_predictions": 4, "df_listings_pd": 5}
    code = _ml_export(dialect, parameter_lines=[f"{k} = {v}" for k, v in params.items()])
    lines = code.splitlines()
    assert "model_2.fit(df_train_2[features_2], df_train_2['price'])" in lines
    assert any(line.startswith("df_predictions_2") for line in lines)
    _write_listings(tmp_path)
    monkeypatch.chdir(tmp_path)
    namespace: dict = {}
    exec(compile(code, "<ml export>", "exec"), namespace)  # noqa: S102 - exercising generated code
    # No generated name rebinds a flow parameter.
    assert {k: namespace[k] for k in params} == params
    assert pd.read_csv(tmp_path / "out.csv")["predicted_price"].notna().all()


# --- helpers ----------------------------------------------------------------------


def _run(code: str, tmp_path: Path, out_name: str = "out.csv") -> pd.DataFrame:
    script = tmp_path / "script.py"
    script.write_text(code, encoding="utf-8")
    result = subprocess.run([sys.executable, str(script)], cwd=tmp_path, capture_output=True, text=True)
    assert result.returncode == 0, f"generated script failed:\n{result.stderr}\n---\n{code}"
    return pd.read_csv(tmp_path / out_name)
