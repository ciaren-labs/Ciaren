---
title: Transformations Reference
description: "Reference for every Ciaren node: inputs, outputs, and 66 transformations for cleaning, reshaping, joining, and validating data, as pandas or Polars code."
search: transformations nodes all reference config pandas polars
---

# Transformations Reference

Ciaren has **72 built-in nodes**: 3 input nodes (File Input, SQL Input and
Storage Input), **66 transformation nodes** for cleaning, reshaping, combining,
validating, charting, analytics, and scripting data, and 3 output nodes (File
Output, SQL Output and Storage Output). Each node maps to one clear dataframe
operation and contributes to the exported Python, in the **pandas**, **polars**,
or **lazy polars** version.

Flows saved with the older single-format file nodes (CSV, Excel, Parquet, JSON
and Text inputs; CSV, Excel and Parquet outputs) still open and run. File Input
and File Output replace them, so they no longer appear in the palette.

This page is the map. **Each node also has its own reference page** with use
cases, full configuration, generated code, and tips. Follow the links below or
use the sidebar.

::: info Source of truth
The authoritative list lives in
[`backend/app/engine/registry.py`](https://github.com/ciaren-labs/Ciaren/blob/main/backend/app/engine/registry.py).
Each node's `type` (shown on its page) is the value stored in the flow graph at
`node.type`; its settings live at `node.data.config`.
:::

::: tip Flow assistant
Describe a step to the [flow assistant](/guide/flow-assistant) and it can add and
configure most built-in nodes for you. It never writes Python Transform, SQL or
Storage input/output nodes, legacy single-format outputs, Train Forecaster or
plugin nodes, so add those in the editor. Expression nodes (Filter by Expression,
Calculated Column, Assert Expression) are highlighted for your review.
:::

## Node categories

The node palette (left panel in the editor) groups all nodes into color-coded categories. Click a category to expand it, then drag a node onto the canvas or click to place it.

![Flow editor showing the node palette with Inputs, Cleaning, Columns, Reshape, Analytics, Data Quality, Charts, Machine Learning, and Outputs categories](/screenshots/editor-full.png)

<NodeCategoryGrid />

## How nodes connect

A flow is a graph of `nodes` and `edges` (React Flow-compatible). Most nodes have
a single input handle (`in`) and output handle (`out`). Two are special:

- **[Join](./join.md)** has two inputs: `left` and `right`.
- **[Union / Concat](./union-concat.md)** accepts any number of inputs.

A minimal complete pipeline always starts with at least one **Input** node and
ends with at least one **Output** node, or a terminal that persists a result on
its own, like an ML train node or a [chart node](./charts.md). Everything in
between is optional cleaning and transformation.

<FlowPipeline :nodes='[
  {"type":"input","label":"Input node","detail":"File · SQL · Storage"},
  {"type":"clean","label":"Clean nodes","detail":"columns · nulls · rows · text · numeric"},
  {"type":"transform","label":"Transform nodes","detail":"reshape · combine · analytics"},
  {"type":"quality","label":"Quality nodes","detail":"assert contracts on your data"},
  {"type":"output","label":"Output node","detail":"File · SQL · Storage"}
]' />

## Choosing the right node

| I want to... | Use |
| -------------- | ----- |
| Remove columns | [Drop columns](./drop-columns.md) |
| Fix column names | [Rename columns](./rename-columns.md) |
| Swap one value for another in a column | [Replace values](./replace-values.md) |
| Trim, change case, pad or measure text | [String transform](./string-transform.md) |
| Keep only some columns | [Select columns](./select-columns.md) |
| Change a column's type | [Change types](./cast-types.md) |
| Remove rows with missing values | [Drop nulls](./drop-nulls.md) |
| Fill missing values | [Fill nulls](./fill-nulls.md) |
| Remove duplicate rows | [Remove duplicates](./remove-duplicates.md) |
| Keep rows matching a condition | [Filter rows](./filter-rows.md) |
| Order rows | [Sort rows](./sort-rows.md) |
| Keep the first N rows (optionally skipping some) | [Limit rows](./limit-rows.md) |
| Take a reproducible random subset | [Sample rows](./sample-rows.md) |
| Filter on a multi-condition expression | [Filter by expression](./filter-expression.md) |
| Join columns into one text field | [Combine columns](./combine-columns.md) |
| First non-null across columns | [Coalesce columns](./coalesce-columns.md) |
| Split a delimited/list column into rows | [Split to rows](./split-to-rows.md) |
| Moving average / rolling window | [Rolling aggregate](./rolling-aggregate.md) |
| Row-over-row delta or % change | [Row difference](./row-difference.md) |
| Days/hours between two dates | [Date difference](./date-difference.md) |
| Assert values are in an allowed set | [Assert values in set](./assert-values-in-set.md) |
| Create a new computed column | [Calculated column](./calculated-column.md) |
| Sum / count / average by group | [Group by + aggregate](./group-by-aggregate.md) |
| Read an uploaded file | [File input](./file-input.md) |
| Read from S3 / GCS / Azure Blob | [Storage input](./storage-input.md) |
| Write to S3 / GCS / Azure Blob | [Storage output](./storage-output.md) |
| Read from a database | [SQL input](./sql-input.md) |
| Write to a database table | [SQL output](./sql-output.md) |
| Write a CSV, Excel, Parquet, JSON or text file | [File output](./file-output.md) |
| Combine two datasets on a key | [Join](./join.md) |
| Stack datasets row-wise | [Union / Concat](./union-concat.md) |
| Reshape long ↔ wide | [Pivot](./pivot.md) / [Unpivot](./unpivot.md) |
| Bucket a number into bands | [Bin column](./bin-column.md) |
| Round numbers | [Round numbers](./round-numbers.md) |
| Drop or clip outliers | [Remove outliers](./remove-outliers.md) |
| Split a date into year/month/… | [Extract date parts](./extract-date-parts.md) |
| Turn date text into real dates | [Parse dates](./parse-dates.md) |
| Split one column into several | [Split column](./split-column.md) |
| Recode values (A→Pass, B→Pass…) | [Map values](./map-values.md) |
| Rank, running total, lag/lead | [Window function](./window-function.md) |
| Bucket with custom if/else logic | [Conditional column](./conditional-column.md) |
| Assert a column has no nulls | [Assert not null](./assert-not-null.md) |
| Assert no duplicate rows | [Assert unique](./assert-unique.md) |
| Assert values are within a range | [Assert value range](./assert-value-range.md) |
| Assert a boolean expression | [Assert expression](./assert-expression.md) |
| Assert row count in bounds | [Assert row count](./assert-row-count.md) |
| Save a chart of the results on every run | [Chart nodes](./charts.md) |
| Run arbitrary Python on a frame | [Python transform](./python-transform.md) |
| Train, score and evaluate a model | [Machine Learning nodes](./machine-learning.md) |
| Hold out data for ML evaluation | [Train/Test Split](./train-test-split.md) |
| Scale numeric features | [Scale Features](./scale-features.md) |
| Encode categorical fields | [Encode Categories](./encode-categories.md) |
| Select numeric predictors | [Select Features](./select-features.md) |
| Explore principal components | [Reduce Dimensions](./reduce-dimensions.md) |

## Generated code: pandas and polars

Every node implements both `to_python_code` (pandas) and `to_polars_code`
(polars), so [exporting a flow](/guide/engines#code-export-pandas-polars-and-lazy-polars) gives you a runnable
script in either dialect. Each reference page shows both the **pandas** and
**Polars** export for the same configuration. ML steps use
pandas/scikit-learn, so the Polars flow exporter inserts conversions around them.
Sampling algorithms and fraction rounding can differ between engines; see
[Sample rows](./sample-rows.md). Tests compare each export with its engine's
runtime behavior.

## Current limitations

| Limitation | Workaround |
| ----------- | ----------- |
| Join takes two inputs at a time | Chain multiple join nodes |
| `rank`/`dense_rank` rank by a single order column | Pre-sort, or use a calculated key |
| `calculatedColumn` evaluates arithmetic expressions | For complex logic, use [Conditional column](./conditional-column.md), [Python transform](./python-transform.md), or export and edit the Python |
| `pythonTransform` scripts run without sandboxing | Ciaren is local-first; only run scripts from sources you trust |

## Custom transformations

Need a node that isn't built in? Use [Python transform](./python-transform.md)
as an escape hatch for one-off scripts, build a
[plugin node](/plugins/first-plugin) when you want a reusable extension. Core
nodes are kept selective; propose one in an issue only when it is broadly useful
and fits the lightweight built-in toolbox.
Each transformation implements `validate_config`, `execute`, `to_python_code`,
and `to_polars_code`, and is registered in `app/engine/registry.py` with tests.

## Next steps

- [Examples](/examples/sales-analysis): sample workflows end to end
- [Engines](/guide/engines): polars vs. pandas and code export
- [REST API](/api/rest-api): driving flows programmatically
