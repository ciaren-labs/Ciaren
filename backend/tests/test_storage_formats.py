"""All five file formats round-trip through the storage serializer and the local
storage connector (the connection auto-created at startup)."""

from __future__ import annotations

import pandas as pd
import pytest

from app.connectors.storage_base import (
    FILE_FORMATS,
    StorageSpec,
    deserialize_dataframe,
    serialize_dataframe,
)

_DF = pd.DataFrame({"a": [1, 2, 3], "b": ["=1+1", "{=1+1}", "https://example.invalid/data"]})


@pytest.mark.parametrize("fmt", FILE_FORMATS)
def test_serializer_roundtrip(fmt):
    data, content_type = serialize_dataframe(_DF, fmt)
    assert isinstance(data, bytes) and data
    assert content_type
    back = deserialize_dataframe(data, fmt)
    # csv/excel/parquet/json preserve the column names; text collapses to one column.
    if fmt == "text":
        assert len(back) == len(_DF)
    else:
        pd.testing.assert_frame_equal(back, _DF)


def test_serializer_rejects_unknown_format():
    from app.connectors.base import ConnectorError

    with pytest.raises(ConnectorError, match="Unsupported format"):
        serialize_dataframe(_DF, "yaml")
    with pytest.raises(ConnectorError, match="Unsupported format"):
        deserialize_dataframe(b"{}", "yaml")


@pytest.mark.parametrize("writer", ["serializer", "local", "pandas", "polars"])
@pytest.mark.parametrize("value", ["=1+1", "{=1+1}", "https://example.invalid/data"])
def test_excel_writers_preserve_literal_strings(tmp_path, writer, value):
    from datetime import datetime
    from io import BytesIO

    from openpyxl import load_workbook

    from app.connectors.local_storage import LocalStorageConnector
    from app.engine.backends import get_engine

    stamp = datetime(2026, 1, 2)
    frame = pd.DataFrame({value: [value, None], "number": [7, 8], "date": [stamp, None], "flag": [True, False]})
    destination = tmp_path / "literal.xlsx"
    if writer == "serializer":
        payload, _ = serialize_dataframe(frame, "excel")
        source = BytesIO(payload)
    else:
        if writer == "local":
            LocalStorageConnector().write_file(
                StorageSpec(provider="local", bucket=str(tmp_path)), frame, destination.name, "excel", "overwrite"
            )
        else:
            engine = get_engine(writer)
            output_path = destination.with_suffix("") if writer == "polars" else destination
            engine.write(engine.from_pandas(frame), str(output_path), "excel")
        source = destination
    workbook = load_workbook(source, data_only=False)
    try:
        sheet = workbook.active
        for coordinate in ("A1", "A2"):
            cell = sheet[coordinate]
            assert cell.value == value
            assert cell.data_type == "s"
            assert cell.hyperlink is None
        assert sheet["A3"].value is None
        assert sheet["B2"].value == 7
        assert sheet["C2"].value == stamp
        assert sheet["D2"].value is True
    finally:
        workbook.close()


@pytest.mark.parametrize("fmt", FILE_FORMATS)
def test_local_connector_writes_and_reads_every_format(tmp_path, fmt):
    from app.connectors.local_storage import LocalStorageConnector

    conn = LocalStorageConnector()
    spec = StorageSpec(provider="local", bucket=str(tmp_path))
    ext = {
        "csv": "csv",
        "tsv": "tsv",
        "excel": "xlsx",
        "parquet": "parquet",
        "json": "json",
        "jsonl": "jsonl",
        "text": "txt",
    }[fmt]
    path = f"out.{ext}"

    conn.write_file(spec, _DF, path, fmt, "overwrite")
    assert (tmp_path / path).exists()
    back = conn.read_file(spec, path, fmt)
    assert len(back) == len(_DF)
    if fmt != "text":
        pd.testing.assert_frame_equal(back, _DF)
