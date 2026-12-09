---
title: Flow Parameters
description: Make a Ciaren flow reusable with typed, named parameters that you reference in node fields and supply at run, preview, schedule, API call, and export time.
search: parameters variables runtime override placeholder reusable flow date input path
---

# Flow Parameters

Parameters make a flow reusable. Declare named, typed values once, reference
them in any node field with `{{ name }}`, and supply different values for each
run or schedule. Instead of one flow per file or per date, you keep one flow and
pass `{{ keep }}` or `{{ run_date }}`.

## How parameters work

<ParamFlow
  :params='[
    {"name":"run_date","type":"string","default":"2026-06","description":"Month to export"},
    {"name":"keep","type":"integer","default":"100","description":"Max rows to keep"}
  ]'
  :nodeExample='{"label":"Limit Rows","field":"Number of rows","ref":"keep"}'
  :overrides='[
    {"source":"run","label":"Per-run override","value":"highest priority"},
    {"source":"schedule","label":"Per-schedule override","value":"if no run value"},
    {"source":"default","label":"Declared default","value":"fallback"}
  ]'
/>

A run, schedule or API call resolves each parameter to a value before the flow
executes. An export has no run values, so it uses the declared defaults and
writes them as variables you can edit:

![A Limit Rows node whose field holds {{ keep }}. On a run, schedule or API call, Ciaren picks the run override, then the schedule override, then the default, and substitutes a typed value. On export, it uses the default and writes keep = 100 at the top of the script](/illustrations/concepts/parameters-resolution.svg)

## Declaring parameters

In the flow editor, click **Parameters** in the top bar to open the parameter editor:

![Flow parameters dialog: empty state with "Add parameter" button and the {{ name }} syntax hint](/screenshots/parameters-dialog.png)

Each parameter has:

| Field | Required | Description |
| --- | --- | --- |
| **Name** | Yes | Starts with a letter, then letters, digits or underscores. Used as `{{ name }}` and as the variable name in exported code. |
| **Type** | Yes | `string`, `integer`, `number`, or `boolean`. Controls how values are coerced. |
| **Default** | No | Used when no value is supplied. **Leave blank to make the parameter required** at run time. |
| **Description** | No | Shown next to the field when running and as a comment in exported code. |

The button shows a badge with the number of declared parameters. Adding or
editing parameters marks the flow **unsaved**; click **Save** to persist them
(they're stored on the flow's graph, so they travel with import/export).

::: warning Reserved names
A name can't be a Python keyword (`class`, `for`, `import`, …) or one of the
exported script's own identifiers (`pd`, `pl`, `np`, `os`, `df`, or `df_` plus a
number), because each parameter becomes a top-level variable in the generated
code.
:::

## Referencing a parameter

Type `{{ name }}` into any node config field. When you select a node, the sidebar
lists the available parameters as chips and warns if a field references a name you
haven't declared.

There are two substitution styles. A name that is not declared is left as
written, so literal braces never cause an error.

- **Whole-field reference**: a field whose entire value is `{{ keep }}` receives
  the **typed** value, so an `integer` parameter feeds a numeric field (e.g.
  *Limit rows → Number of rows* = `{{ keep }}`).
- **Embedded reference**: a reference inside a larger string is interpolated as
  text, e.g. a storage path `data/{{ run_date }}.csv`.

Bindings chosen from a dropdown (the dataset on an input node, or a connection)
are **not** meant to be parameterized; pick those in the UI.

## Supplying values

Precedence is **per-run override → per-schedule override → declared default**.

### Running

Click **Run** on a flow that has parameters and a dialog opens, pre-filled with
each parameter's default. Required parameters (no default) must be filled before
the run can start. A blank optional field falls back to its default.

### Scheduling

When you create or edit a schedule for a parameterized flow, the form shows a
**Parameter values** section. Values entered there apply to **every** run the
schedule fires; blanks fall back to defaults. This is how one flow backs several
schedules that differ only by their parameter values.

### Over the API

Pass a `parameters` object to the run endpoint:

```bash
curl -X POST http://localhost:8055/api/flows/{flow_id}/runs \
  -H "Content-Type: application/json" \
  -d '{ "parameters": { "run_date": "2026-07", "keep": 100 } }'
```

Unknown names, missing required values, and values that don't match the declared
type are rejected with a `400` before the run starts. The resolved values are
recorded on the run (visible on the run detail page) and re-used by **Retry**.

## Previewing

Previews use each parameter's default, so what you preview matches a default
run.

## Exported code

Parameters become real variables at the top of the generated pandas and polars
scripts, so the export is runnable as-is and easy to tweak. This flow limits
`sales.csv` to `{{ keep }}` rows and writes a File Output named
`sales_{{ run_date }}`:

```python
import pandas as pd

# Flow parameters — override these to re-run with different values.
keep = 100  # Max rows to keep
run_date = '2026-06'  # Month to export

df_sales = pd.read_csv('sales.csv')
df_sales = df_sales.head(keep)
df_sales.to_csv('sales_{}'.format(run_date) + '.csv', index=False)
```

Whole-field references render as the bare variable (`df.head(keep)`); embedded
references render as a `str.format` call (`'sales_{}'.format(run_date)`). The
export needs a value for every parameter: a required parameter (no default)
makes the export fail with `Parameter '<name>' has no value` until you give it
a default.

## Tips & gotchas

- **Required vs. optional**: leave the default blank to force a value at run
  time; give a default to make the parameter optional.
- **Type mismatches**: the editor validates defaults against the type, and the
  backend re-validates every value, so a bad value is a clear error, not a silent
  failure.
- **Changing specs after scheduling**: if you remove or rename a parameter that a
  schedule still overrides, those fired runs will error; update the schedule too.
- **Don't parameterize the dataset/connection picker**: those are environment
  bindings selected in the UI, not text fields.

::: danger Security: parameters are text substitution, not a sandboxed value
`{{ name }}` is a plain string replacement; it has no idea what the field it's
writing into means. Most fields (filter values, file paths, column names) are
inert once substituted. A few fields are **not**: they interpret their text as
code or a query.

- A **pythonTransform** `script` that embeds a parameter: an override can close
  a quoted string early and add further Python statements (the script already
  runs unsandboxed; see [Security Policy](https://github.com/ciaren-labs/Ciaren/blob/main/SECURITY.md)).
- A **filterExpression**, **assertExpression**, or derived-column `expression`:
  parameters feed straight into `pandas.eval()` / `df.query()`.
- A **sqlInput** `query` (in "query" mode): parameters are spliced into the
  literal SQL text, not bound as query parameters, so an override can change
  the query's logic (widen a `WHERE`, add a clause), not just its value.

Only reference a parameter inside one of these fields if every caller who can
supply a run-time value (via the run API, a schedule, or your own app) is as
trusted as the flow's author. If you're exposing "run this flow with
end-user-supplied values" from your own application, don't let that untrusted
input land in a script, expression, or SQL query field; put it in a plain
filter/path/value field instead.
:::

The sidebar warns inline whenever a node like this references a parameter, so
the risk is visible right where you'd add the reference:

![Python Transform node sidebar showing a warning that the "greeting" parameter referenced in the script runs as code, not a bound value](/screenshots/parameters-security-warning.png)

## Next steps

- [Scheduling](./scheduling.md): apply per-schedule parameter values
- [Engines (polars / pandas)](./engines.md): export and run on either engine
- [Runs API](/api/runs) · [Schedules API](/api/schedules)
