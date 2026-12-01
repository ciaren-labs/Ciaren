---
title: "What the Ciaren flow assistant can build"
description: "The nodes the assistant can add or edit, what it refuses to create, how it checks a draft on placeholder rows, and the size limits of one request."
search: flow assistant nodes allowlist expressions limits tool calling guided plans placeholder rows checks plugin python transform cannot delete
---

# What the assistant can build

The assistant adds and edits a fixed set of built-in nodes. Anything outside that set is yours to add in the editor.

## Nodes it can use

| Area | Nodes |
| --- | --- |
| Inputs and outputs | File Input and File Output; existing format-specific inputs stay readable |
| Rows | Filter, Sort, Limit, Sample, Remove Duplicates, Drop or Fill Nulls, Remove Outliers, Explode |
| Columns | Select, Drop, Rename, Cast, Combine, Coalesce, Replace or Map Values, String Transform, Split, Round, Bin, Conditional Column, date parts, date parsing and date difference |
| Combine and reshape | Join, Concatenate, Group By, Pivot, Unpivot, Window, Rolling Aggregate, Row Difference |
| Data quality | Assert Not Null, Unique, Value Range, Row Count, Values in Set and Assert Expression |
| Charts | Bar, Line, Area, Scatter, Pie, Histogram, Box Plot and Heatmap |
| Machine learning (ML extension) | Select Features, Scale, Encode, Reduce Dimensions, Train/Test Split, classifier and regressor models, training for classification, regression, clustering and dimensionality reduction, Predict, Evaluate, Feature Importance and Cross Validate |

Filter Expression, Calculated Column and Assert Expression accept a short arithmetic or comparison expression such as `price * qty > 100`. The server allows only column references, numbers, single-quoted text, comparison and arithmetic operators and the functions `abs`, `sqrt`, `exp`, `log10`, `log1p`, `sin`, `cos`, `floor` and `ceil`. The proposal highlights these nodes so you can read the expression before saving.

## What it will not do

On an existing flow the assistant can add nodes, change the settings of nodes of the types above and rewire connections.

- It cannot delete a node that was already on the canvas. Remove those yourself.
- Nodes of any other type stay as they are. The assistant can neither edit them nor connect to them.
- It never writes Python Transform nodes, database or cloud storage connectors, format-specific outputs, forecasting models or plugin nodes.
- It cannot change credentials or file paths.
- Model settings are limited to the documented hyperparameters with upper bounds, for example at most 500 trees and 20 cross-validation folds.

A request that needs anything else ends with an explanation instead of a partial flow.

## Limits of one request

| Limit | Value |
| --- | --- |
| Request text | 1,500 characters |
| Canvas size | 80 nodes and 160 connections |
| Columns read per dataset | 64 |
| Edit operations per change | 24 |
| Provider calls per Build turn | 14, with at most 40 tool calls, within 120 seconds |
| One provider call | 35 seconds, 4,096 output tokens, 48 KB request |
| One tool call | 15 seconds |

The assistant can use the datasets you select in the panel and those already on the canvas. If a turn reaches its call limit, the assistant validates the latest draft and returns it when it passes, or returns it flagged as unchecked. Review an unchecked draft before applying it.

## How it checks its work

Build with a tool-calling model checks its work on placeholder rows. Each input keeps its column names, types, row count (up to 200 rows), distinct-value counts and whether a column has nulls, but every value is generated. Each check previews at most 50,000 rows and 2 million cells per node within 15 seconds.

- Types and wiring are checked before you see the proposal.
- A value-dependent failure, such as text that does not parse as a date, appears when you run the flow. **Diagnose** can then look at it.
- Data-quality nodes such as Assert Row Count pass their rows through in these checks and run when you run the flow.
- Columns named after values, such as one-hot or pivot columns, have generated names in these checks, so the assistant cannot select them by name. A model node then uses every column except the target.

Because no check reads real values, its outcome cannot answer a guess about your data, for example whether a filter matches any row.

## Models without tool calling

Ciaren does not enable tool calling for the prelisted OpenCode Console models. With them, Build uses guided plans instead:

- up to six steps on one dataset using Limit, Sort, Drop Nulls, Remove Duplicates, Select or Drop Columns, Filter and Group By;
- the two-input Join, described in [Walkthroughs](flow-assistant-walkthroughs.md#join-two-datasets);
- the three-CSV shipping regression, described in the same page.

Group By can sum or average numeric columns and count non-null values. Use different columns for grouping and aggregation. For example, ask Build to group by `city`, sum `units`, sort the totals descending and keep the top two cities. The result keeps the grouping and aggregation columns under their original names. Ciaren checks grouping settings, wiring and column types before showing the proposal.

A request for charts, models or other nodes is declined with a suggestion to choose a model with tool calling or to edit the canvas, or it returns no change. A model you type is assumed to support tool calling.

## Where the tools run

The tools run inside the Ciaren server against the installed node registry and the same validation as the editor. Every edit passes an allowlist of node types and settings before anything runs, and nothing is saved until you choose **Apply and save**. In Build, nodes of types outside the allowlist, such as plugin, code and connector nodes, stay locked. In Diagnose, flows that contain them receive the local diagnosis and read-only recommendations based on node types, wiring and the failure category.

The assistant has no shell, generic network or file tools, direct repository access or arbitrary code generation, and Ciaren runs no MCP listener for it. To drive Ciaren from your own agent, see [Connect your own agent](external-agent.md).
