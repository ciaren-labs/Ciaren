---
title: Engines (polars / pandas)
description: Run Ciaren flows on pandas or Polars, pick the engine per flow or per run, and export pandas, Polars, lazy Polars, or Jupyter notebook code.
search: engines polars pandas default execution mode export code timeout
---

# Engines: polars & pandas

The same visual flow runs on either **polars** or **pandas**. Every
transformation node knows how to run on both and how to generate code for both.

## Which engine runs

A run picks its engine in this order: the engine sent with the run, then the
engine saved with the flow, then the server default, **polars**.

![Engine choice for a run: an engine named in the run wins, then the engine saved with the flow, then the server default polars; the run records the engine it used](/illustrations/concepts/engine-choice.svg)

- **Editor runs** send the engine in the editor toolbar. A new flow starts on
  **pandas**; the choice is saved with the flow.
- **Preview** always runs on pandas, whatever the toolbar shows.
- **API runs** that send no engine use the flow's saved engine, then the server
  default.

You can change the server-wide default:

```bash
# backend/.env
CIAREN_DEFAULT_ENGINE=pandas
```

```bash
# or per process
ciaren serve --engine pandas
```

## Choosing an engine per run

To override the saved engine for one run over the API, pass it in the run body:

```bash
curl -X POST http://localhost:8055/api/flows/{flow_id}/runs \
  -H "Content-Type: application/json" -d '{"engine": "pandas"}'
```

The engine is **recorded on the run**, so you can see which engine produced a
given output.

## Code export: pandas, polars, and lazy polars

`POST /api/flows/{flow_id}/export/python` returns **three** versions of the flow's
code, all generated from the same graph. In the editor's **Generated code** dialog
they appear as three tabs (click **Export** in the toolbar):

![Switching the Generated code dialog between pandas, Polars, and lazy Polars: the code regenerates live from the same graph](/screenshots/export-python-code.gif)
 All three are standalone and readable; use whichever
your downstream code prefers.

Exported scripts and notebooks run with the permissions and dependency settings
of the environment where you execute them. Ciaren's server-side path restrictions
and connector policies are not carried into a standalone program. Review imported
code and model locations before running it; model loaders use that environment's
SDK configuration and can deserialize executable model artifacts.

:::code-group

```python [pandas]
import pandas as pd

df_sales = pd.read_csv('sales.csv')

df_sales = (
    df_sales.dropna(subset='amount')
    .groupby('region', dropna=False)
    .agg({'amount': 'sum'})
    .reset_index()
)

df_sales.to_csv('summary.csv', index=False)
```

```python [polars (eager)]
import polars as pl

df_sales = pl.read_csv('sales.csv')

df_sales = (
    df_sales.drop_nulls(subset='amount')
    .group_by('region')
    .agg(pl.col('amount').sum())
)

df_sales.write_csv('summary.csv')
```

```python [polars (lazy)]
import polars as pl

df_sales = pl.scan_csv('sales.csv')  # LazyFrame: reads only what's needed

df_sales = (
    df_sales.drop_nulls(subset='amount')
    .group_by('region')
    .agg(pl.col('amount').sum())
)

df_sales.collect().write_csv('summary.csv')  # single optimised query runs here
```

:::

Each input frame is named after its dataset file (`sales.csv` → `df_sales`) or
SQL table, so the script talks about your data, not `df_1`. Steps on a straight
chain fuse into one fluent method chain on a single variable, the way a person
would write it, and blank lines separate the reads, each chain, and the writes.
A step whose result feeds **several** later nodes (a fan-out, or a join input)
keeps its own `df_N` variable, since it must stay alive for every consumer.

### Lazy polars (for large inputs)

The `polars (lazy)` variant reads with `scan_*` and builds a single
**`LazyFrame`** query that only materializes at the final `collect()`. This lets
polars apply projection and predicate pushdown (read fewer columns, filter at the
scan) and optimize joins, a real speedup on large files for no change in results.

Some nodes have no lazy equivalent: [Pivot](/transformations/pivot),
[Sample rows](/transformations/sample-rows),
[Remove outliers](/transformations/remove-outliers),
[Bin column](/transformations/bin-column) (equal-width mode),
[Filter by expression](/transformations/filter-expression),
[Python transform](/transformations/python-transform), and the six
**Data Quality** assert nodes (Assert not null, Assert unique, Assert value
range, Assert expression, Assert values in set, Assert row count) and the
machine-learning nodes. The lazy
export materializes around just those steps (`.collect()` … `.lazy()`) and
keeps the rest of the plan lazy.

| Export dialect | When to choose |
| --- | --- |
| **pandas** | Existing pandas workflows, Jupyter notebooks, team familiarity |
| **polars (eager)** | Default: fast, low-memory, idiomatic polars |
| **polars (lazy)** | Large files; lets polars push down filters and projections |

### Freeing intermediates (lower peak memory)

Pass `?free_intermediates=true` (the **Free intermediate tables (`del`)** checkbox
in the export dialog) to add a `del` after each dataframe's last use in the pandas
and eager-polars scripts. This releases intermediate tables sooner, lowering peak
memory on long pipelines. A fully linear flow already reuses one variable
throughout, so it has nothing to `del`; the option matters for flows with
fan-outs or joins, where intermediates outlive the next step. The lazy script is
unaffected: its variables are query plans, not materialized data, so there is
nothing to free.

### Jupyter notebooks (`.ipynb`)

Each tab in the export dialog also has a **Download .ipynb** button that saves
that variant as a Jupyter notebook named after the flow (`<flow name>.ipynb`).
The notebook holds the same code as the script: a title cell, then one code cell
per paragraph (imports, parameters, each read, chain, and write). Cells split
only between top-level statements, so a multi-line block such as a
[Python transform](/transformations/python-transform) function stays in one cell
and the notebook runs top to bottom. It opens in JupyterLab, classic Notebook,
VS Code, and `nbconvert`.

The title displays the flow name as literal text, with line breaks replaced by
spaces. The export treats Markdown and HTML syntax in a name as literal title
text. Review the code cells before running a notebook from an
untrusted workflow author.

Over the API, pass `?include_notebooks=true` to get the notebooks in the
`notebook`, `notebook_polars`, and `notebook_polars_lazy` fields (see the
[Flows API](/api/flows)). They are `null` by default, so a plain export stays
small.

### Streaming reads at runtime (polars)

The above is about *exported code*. Inside Ciaren, the **polars** engine also
loads CSV and Parquet inputs with a streaming reader (`scan_*` + a streaming
`collect`), so a large input file is parsed in batches instead of all at once,
lower peak memory at the point that usually dominates it. The result is identical
to a plain read, so nothing else about your flow changes. (The pandas engine
reads eagerly.)

## Execution mode: thread vs. process

Flow compute is synchronous (pandas/polars), so Ciaren runs it **off the event
loop** to avoid blocking the API. `EXECUTION_MODE` selects how:

| Mode | Parallelism | Notes |
| --- | --- | --- |
| **`thread`** (default) | GIL-limited *across* runs; polars is still multi-core *within* a run | Simplest and fully featured (precise cancel, plugin node hooks); the right choice for local/interactive use |
| **`process`** | True multi-core across concurrent runs | Crash isolation and real timeout enforcement, but coarser cancel, no node-level plugin hooks, and slower first run (worker spawn); only picklable args cross the boundary; the DB session stays in the parent |

```bash
ciaren serve --execution-mode process
```

**Recommendation:** stay on `thread` unless Ciaren runs as a long-lived shared
server with scheduled jobs, or you need concurrent pandas-heavy runs to use
multiple cores. The full decision guide (including cancellation, timeout, and
plugin-hook trade-offs) is in
[Advanced Setup → Execution tuning](/guide/execution-tuning).

## Run timeouts

`RUN_TIMEOUT_SECONDS` (default `0` = no limit) abandons a run that overruns:

- in **`process`** mode, the worker process is recycled to reclaim the CPU,
  immediately if no other run shares the pool, otherwise deferred until they
  finish, so one hung run can't abort its neighbors;
- in **`thread`** mode, the run is abandoned (the thread itself finishes).

```bash
# backend/.env
CIAREN_RUN_TIMEOUT_SECONDS=300
```

Each node also records a `duration_ms` in the run, so you can spot the slow step.

## Notes & gotchas

- The two engines aim for equivalent results, but edge cases (null handling,
  dtype inference, ordering) can differ. The exported code mirrors exactly what
  each engine does.
- `calculatedColumn` uses pandas `df.eval` and polars `pl.sql_expr` under the
  hood; keep expressions to arithmetic over columns (e.g. `price * quantity`).

## See also

- [Transformations Reference](/transformations/overview): per-node generated code
- [CLI Reference](/guide/cli): `--engine`, `--execution-mode`, and env vars
- [Projects & Runs](/guide/projects-and-runs): inspecting run results
