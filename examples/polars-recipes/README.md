# Five Polars recipes, with checks

Split a column, pivot long to wide, bin numbers, one-hot encode, and turn
Excel into Parquet in Polars 2.2. Each recipe runs next to its pandas
equivalent and a check for the quiet failure it can have:

| Task | Quiet failure | Check |
|---|---|---|
| Split a column | `split_exact` drops extra pieces | count delimiters per row |
| Long to wide | `aggregate_function="sum"` writes 0 into empty cells (Polars 1.32 and later) | unpivot round trip |
| Bin a column | `bin_intervals` is left-closed by default, so edge values move up a band | row-by-row comparison with pandas |
| One-hot encode | `to_dummies` changes the columns with each batch | flags per row, fixed category list |
| Excel to Parquet | text in a numeric column becomes null | list the values that fail the cast |

In Ciaren, these steps are the Split Column, Pivot, Bin Column, Encode
Categories, and File Input and Output nodes. This folder is plain Python; you
don't need Ciaren to run it.

## Run

From this directory, with Python 3.12+ and [uv](https://docs.astral.sh/uv/):

```sh
uv run --no-project --isolated --with-requirements requirements-lock.txt python recipes.py
```

The script generates its own data with a fixed seed, writes it to `data/`,
prints every result and check, and saves `figures/quartile_bins_ties.png`.
[output.log](output.log) holds the run with Polars 2.2.0 and pandas 3.1.2.

`pivot_fill.py` is the pivot check run on several Polars versions, for example:

```sh
uv run --no-project --isolated --with polars==1.31.0 python pivot_fill.py
```

[pivot_fill_by_version.log](pivot_fill_by_version.log) shows the change:
1.31.0 and earlier return null for the empty cell, 1.32.0 and later return 0.
