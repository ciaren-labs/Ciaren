# SPDX-License-Identifier: AGPL-3.0-only
"""Write data strings literally, including XlsxWriter's legacy array formulas."""

from pathlib import Path
from typing import Any

import pandas as pd
import polars as pl
from xlsxwriter import Workbook


def _write_string(worksheet: Any, row: int, column: int, value: str, cell_format: Any = None) -> int | None:
    # Let the writer retain its existing empty-cell formatting behavior.
    return worksheet.write_string(row, column, value, cell_format) if value else None


def write_pandas_excel(frame: pd.DataFrame, destination: Any) -> None:
    with pd.ExcelWriter(destination, engine="xlsxwriter") as writer:
        worksheet = writer.book.add_worksheet("Sheet1")
        worksheet.add_write_handler(str, _write_string)
        frame.to_excel(writer, index=False)


def write_polars_excel(frame: pl.DataFrame, destination: str) -> None:
    # Match Polars' native workbook defaults while overriding string dispatch.
    path = Path(destination)
    path = (path if path.suffix else path.with_suffix(".xlsx")).expanduser().resolve()
    workbook = Workbook(path, {"nan_inf_to_errors": True, "default_date_format": "yyyy-mm-dd;@"})
    worksheet = workbook.add_worksheet()
    worksheet.add_write_handler(str, _write_string)
    frame.write_excel(workbook=workbook, worksheet=worksheet)
    # Like Polars, publish only after serialization succeeds. Closing on an
    # exception would replace an existing destination with a partial workbook.
    workbook.close()
