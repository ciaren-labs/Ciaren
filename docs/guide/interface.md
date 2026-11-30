---
title: Interface Tour
description: "A tour of the Ciaren visual editor: Projects, Datasets, Connections, Flows and Runs pages, the canvas, node palette, live preview, AI assistant and export."
search: interface ui tour navigation editor canvas assistant panel connections api keys
---

# Interface Tour

This page walks through the main screens of the Ciaren editor and what each
one is for.

## Top-level pages

Every page is reachable from the navigation bar at the top.

![Datasets page: card grid showing uploaded CSV/Parquet files with column counts and version labels](/screenshots/datasets.png)

- **Landing** (`/`): the start page.
- **Projects** (`/projects`): lightweight workspaces that group related datasets
  and flows. A `Default` project always exists. See
  [Projects & Runs](/guide/projects-and-runs).
- **Datasets** (`/datasets`): upload and inspect source files (CSV, TSV, Excel,
  Parquet, JSON/JSONL, and text), with versioning. Each dataset has a **Profile**
  tab with per-column statistics (nulls, distinct counts, ranges, top values),
  computed at upload time.
- **Connections** (`/connections`): two sections. **Assistant API keys** holds
  the provider keys for the [flow assistant](/guide/flow-assistant), kept in the
  OS keychain. **Data connections** holds reusable connections for the SQL,
  storage and REST API nodes (databases, S3, GCS, Azure Blob, MLflow and
  plugin connectors). A connection stores a secret reference, never the secret
  itself. See [Database Connections](/guide/connections).
- **Flows** (`/flows`): your saved pipelines; open one to edit it on the canvas.
- **Models** (`/models`): MLflow-tracked model registry: registered models with
  metrics, aliases (`@production`, `@staging`), and lineage back to the flow and
  run that produced each version. Only visible when ML is enabled (on by default).
- **Runs** (`/runs`): execution history; open a run for status, logs, and
  per-node results.
- **Schedules** (`/schedules`): automated flows; see [Scheduling](/guide/scheduling).
- **Plugins** (`/plugins`): install, approve, and manage plugin extensions
  (custom nodes, connectors, and more); see [Plugins Overview](/plugins/overview)
  and [Managing Plugins](/plugins/managing-plugins).
- **Settings** (`/settings`, the gear icon on the right of the navigation bar):
  server configuration such as default engine, execution mode, timeouts, upload
  and scheduler limits, and ML guardrails. Edits survive restarts. See
  [Advanced Setup](/guide/advanced-setup#the-settings-page) for how saved
  overrides interact with `CIAREN_*` environment variables.

## The flow editor

Opening a flow (`/flows/:flowId`) shows the node-based editor, built on
[React Flow](https://reactflow.dev/). The layout has three main regions, plus
the assistant panel when you open it:

![Ciaren flow editor: node palette on the left, canvas in the center, config panel on the right](/screenshots/editor-full.png)

- **Canvas**: where you place and connect nodes. Each node maps to exactly one
  dataframe operation. Drag from a node's output handle to another node's input
  handle to create an edge.
- **Node palette**: 72 nodes grouped into 9 categories, each with its own
  color: **Inputs** (3, emerald), **Cleaning** (9, sky), **Columns** (10,
  indigo), **Reshape** (6, violet), **Analytics** (11, fuchsia), **Data
  Quality** (6, orange), **Charts** (8, rose), **Machine Learning** (16,
  purple), and **Outputs** (3, amber). See the
  [Transformations Reference](/transformations/overview).
- **Config panel**: per-node settings (column selection, operators, target
  types, aggregations). Forms are validated as you type for fast feedback; the
  backend re-validates on run. Click any node to open its config:

  ![Config panel: Fill Nulls node selected, showing Strategy dropdown and column chip selector](/screenshots/editor-node-config.png)
- **Live preview**: open with the **Preview** button, then click **Run preview**
  to fetch a sample of the output (whole flow or the selected node). Flow
  previews use the last saved version of the flow, so save before previewing if
  the canvas has unsaved edits.

  ![Previewing the joined customer-order data (116 rows), then switching to per-column Profile statistics, live, on the canvas](/screenshots/live-data-preview.gif)
- **Profile**: alongside the preview, a **Profile** view shows per-column
  statistics for the selected node's output: null count and percentage, distinct
  count, numeric min/mean/max, datetime range, and the top values for text
  columns. Stats are computed on a bounded sample, so they stay fast on large
  frames. API clients get the same data by sending `profile: true` to the
  preview endpoints.
- **Run**: executes the whole flow and records a run.
- **Export**: generates standalone Python (polars and pandas) for the flow.
- **Assistant**: opens the [flow assistant](/guide/flow-assistant) panel. See
  [The assistant panel](#the-assistant-panel) below.

The toolbar above the canvas also holds the flow name, undo and redo, the
keyboard shortcuts help, the engine picker, **Parameters**, **Schedule** and
**Save**. **Save** shows a small dot while the canvas has unsaved edits.

Building a pipeline is drag, configure, connect, with no code required to start:

![Building a flow from scratch: dropping a File Input, two cleaning nodes, a Train/Test Split and a classifier onto the canvas, then connecting and auto-arranging them](/screenshots/build-flow-from-scratch.gif)

### Canvas shortcuts

Open **Keyboard shortcuts** in the editor toolbar for the current controls.
Use **Backspace** to delete selected nodes or edges, **Shift + drag** to select
nodes in a box, and **Ctrl/Cmd + click** to toggle a node's selection. Hold
**Space** while dragging to pan; scroll or pinch to zoom. Arrow keys move the
selection when a selected node has keyboard focus. **Escape** closes the
shortcut help or a node's context menu.

Copy, paste, duplicate, undo and redo apply outside editable form fields.
Redo accepts **Ctrl/Cmd + Shift + Z** or **Ctrl/Cmd + Y**.

## The assistant panel

Choose **Assistant** in the toolbar, or **Ask the assistant** at the bottom of
the canvas, to open the panel. It docks to the right of the canvas and fills
the screen on a narrow window. A dot on the button means a reply arrived while
the panel was closed; a request keeps running while it is closed.

- **Conversation** is where you ask. Choose a task (**Build**, **Guides** or
  **Diagnose**), type a request of up to 1,500 characters, and press Ctrl+Enter
  or the send button. A **Build** proposal lists every added or updated node and
  connection, with **Apply and save**, **Regenerate**, **Edit request** and
  **Discard**. The **On device** tools, **Check canvas** and **Explain selected
  node**, need no provider.
- **Activity** lists the changes the assistant saved to this flow and lets you
  preview and confirm a reversal.

Without an API key, the panel shows **Connect a provider** with an **Open
connections** button. The [flow assistant guide](/guide/flow-assistant) covers
what it can build, what data a request sends, and its limits.

## The Connections page

The page has two sections. **Assistant API keys** lists each key with a radio
button to choose the key in use, an **In use** or **Disabled** badge, an
**Enabled** switch, and edit and remove buttons. **Add API key** opens a form
for the name, provider, model, reasoning effort and the key. **Data
connections** has **Add connection** and a card per connection with **Test**,
edit and delete, including the built-in **Local MLflow** and **Local Storage**
connections. See [Database Connections](/guide/connections) and
[Assistant API keys](/guide/connections#assistant-api-keys).

## Node handles

Most nodes have a single input handle (`in`) and a single output handle (`out`).
Two nodes are different:

- **Join / Merge** has two input handles, `left` and `right`.
- **Concat Rows** accepts multiple inputs: connect as many upstream nodes as
  you need to stack.

## Runs view

A run's detail page (`/runs/:runId`) shows the flow as a read-only DAG.

![Run detail page: DAG with per-node success status and row counts, summary panel on the right](/screenshots/run-detail.png)

Each node reports its status, row and column counts, a small sample of its
output, and its duration. The run also records the engine it used and the
resolved dataset versions, so you can reproduce it.

## Next steps

- [Quick Start](/guide/quick-start): build your first flow
- [Transformations Reference](/transformations/overview): every node and its config
- [Projects & Runs](/guide/projects-and-runs): organizing and monitoring work
