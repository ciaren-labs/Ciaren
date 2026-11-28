---
title: Frequently Asked Questions
description: "Answers to common Ciaren questions: the AI flow assistant, cost and AGPL licensing, system requirements, Windows support, dataset size limits, data privacy, and code export."
search: faq help questions answers ai assistant api key prompt
---

# Frequently Asked Questions

## AI Flow Assistant

### Can Ciaren build a pipeline from a prompt?

Yes, with the AI flow assistant. Open a flow, choose **Assistant → Build**, and
describe the result in your own words. The assistant proposes a complete flow of
ordinary nodes — inputs, cleaning, joins, reshaping, data-quality checks,
charts, and ML training, cross-validation and evaluation. You review the nodes,
settings and connections, then choose **Apply and save**. Nothing is saved
before that, and the assistant never runs the flow: you choose **Run**. After
that you can edit every node by hand. See [Flow assistant](/guide/flow-assistant)
and the [AI quick start](/guide/flow-assistant-quick-start).

### Do I need an API key to use Ciaren?

No. The assistant is optional and needs your own provider API key (OpenAI,
Anthropic, DeepSeek or OpenCode Console). Add it under **Connections →
Assistant API keys**; Ciaren stores it in the OS keychain. The manual editor,
runs, scheduling and Python export need no model key. A ChatGPT or Claude chat
subscription does not include an API key, and the provider can bill API calls.

### Is the assistant in the published release?

Not yet. It is in the source tree after release 0.3.1. `pip install ciaren` and
GitHub Codespaces currently give you 0.3.1, which has no **Assistant** button.
Run a source checkout or the Docker build to use it. The
[AI quick start](/guide/flow-assistant-quick-start#open-an-editor-with-assistant)
has the commands.

### What can't the assistant do?

It does not write Python Transform nodes, SQL or cloud-storage connectors,
format-specific outputs, forecasting models or plugin nodes, and it cannot change
data connections, credentials or file paths. A request that needs any of those ends
with an explanation instead of a proposal; add those nodes in the editor.
Complete proposals need a model with tool calling, which covers the listed
OpenAI, Anthropic and DeepSeek models.

### What does the assistant send to the provider?

By default: your request text, supported node types, the wiring, and column
types, row counts and null and distinct counts from the stored profile. Dataset
rows, file paths, connection details and credentials stay on the server. Column
names are shared only when you opt in for a request. Details are in
[What leaves the server](/guide/flow-assistant#what-leaves-the-server).

## General Questions

### What is Ciaren?

Ciaren is a **local-first visual builder for data and ML workflows**. You build
data transformation and machine-learning pipelines by connecting nodes on a
canvas, or by describing them to the AI flow assistant and reviewing what it
proposes. You preview real data at every step, run flows on **polars** (the
server default) or **pandas**, and export the equivalent Python — readable code
with no proprietary runtime. In Ciaren, a saved pipeline is called a **flow**.

### Who created Ciaren?

Ciaren was created and is maintained by **Rodrigo Arenas**, a
machine-learning engineer and open-source creator —
[personal site](https://www.rodrigo-arenas.com/) ·
[GitHub](https://github.com/rodrigo-arenas) ·
[LinkedIn](https://www.linkedin.com/in/rodrigo-arenas-gomez). It is open-core and
[contributions are welcome](https://github.com/ciaren-labs/Ciaren/blob/main/CONTRIBUTING.md).

### How much does Ciaren cost?

Nothing. Ciaren Core is **free and open source** under AGPL-3.0-only — the full
product, not a trial or a feature-limited tier. There are no paid features
today. If commercial offerings (official premium plugins, enterprise support)
ever ship, they will add things on top; **capabilities that exist in the open
core stay in the open core**.

### What does the AGPL license mean for me?

In plain language:

- **Using Ciaren** — locally or self-hosted inside your company — does not
  obligate you to open-source anything. AGPL source obligations apply when you
  *distribute Ciaren*, or *modify it and offer it to others over a network*.
- **Your flows, your data, and the Python code Ciaren exports are yours.**
  The exported code is ordinary pandas/polars with no Ciaren dependency, so
  the license doesn't follow it.
- **Plugins are not core.** The public Plugin API/SDK at
  `backend/app/plugin_api/` is Apache-2.0 precisely so plugin authors can pick
  their own license — open source, internal, or commercial.

This is a summary, not legal advice — see the [licensing section](https://github.com/ciaren-labs/Ciaren#licensing)
and the license texts for the exact terms.

### Can I build and sell a commercial plugin?

Yes. The Plugin SDK is Apache-2.0 and plugins choose their own license.
The packaging format supports free community plugins and signed commercial
plugins alike — see [Packaging & Distribution](/plugins/packaging-and-distribution).

### Why doesn't Ciaren include every connector in core?

Ciaren is open-core by design, and the core stays intentionally lightweight.
Built-in connectors focus on broadly useful databases, files, storage, and APIs.
Niche databases, SaaS products, internal APIs, and organization-specific systems
belong in plugins built with the public Plugin API/SDK. If the SDK is missing
something you need to build one, open an SDK issue or start a design discussion.

### Is Ciaren production-ready?

Ciaren runs real pipelines on your own machine or server, schedules them and
exports the same logic as ordinary Python. Before you rely on it for important
jobs, check the deployment basics: it has no authentication by default (set
`CIAREN_API_TOKEN` beyond localhost), stores data unencrypted at rest, and has
not had an independent third-party security audit. Pin a version, read the
changelog before upgrading, test flows on representative data and keep backups.

### Can I use Ciaren at work?

Yes, subject to the AGPL-3.0-only terms for Ciaren Core and the separate
Apache-2.0 terms for the public Plugin API/SDK. Review the
[security disclaimers](https://github.com/ciaren-labs/Ciaren/blob/main/SECURITY.md)
before using Ciaren with important data.

## Installation & Setup

### What are the system requirements?

- Python 3.12+ (backend)
- Node.js 22.22.2+ (22.x), 24.15.0+ (24.x), or 26+ — only if you run the frontend
  from source; the PyPI install bundles the visual editor
- SQLite (default, no setup) — or PostgreSQL / MySQL via an async driver
- ~500MB free disk space

You can run the backend on its own and drive it through the
[REST API](/api/rest-api); Node.js is only needed for the visual editor.

### Can I run Ciaren on Windows?

Yes! Ciaren works on Windows, macOS, and Linux.

### Can I deploy Ciaren to the cloud?

Ciaren is local-first by design, and single-user: there are no accounts, roles,
or multi-tenancy. Running it on your own server or VM for yourself or a small
trusted group works (see [Docker](/guide/docker) and
[Advanced Setup](/guide/advanced-setup) for API tokens and reverse-proxy
guidance), but never expose it directly to the internet without an
authentication layer in front. A managed/hosted Ciaren service does not exist.

### How do I uninstall Ciaren?

If you installed from PyPI:

```bash
pip uninstall ciaren
```

Then remove the data directory (`.data` by default, or wherever
`CIAREN_DATA_DIR` points) if you also want to delete your uploaded files, run
outputs, and the SQLite database. If you instead cloned the repository, just
delete that folder. Either way, Ciaren doesn't touch anything outside its own
data directory, so there's no system-level uninstall step.

## Using Ciaren

### Do I need to know Python?

Not to build and run flows — the visual editor guides you through each step,
and previews show you the result of every node. But Ciaren is **Python-native
by design**: it gets most valuable when you (or a teammate) read, review, and
reuse the exported pandas/polars code. If you know some Python, you'll feel at
home; if you don't, the exported code is a good way to learn what your
pipeline actually does.

### Can I load data from a database?

Yes — via the **SQL input** node and a reusable [Connection](/guide/connections).
PostgreSQL, MySQL, SQLite, DuckDB, SQL Server, Snowflake, and MongoDB are
supported. S3, Azure Blob, and GCS are
also available as storage input/output nodes. Plain file formats (CSV, TSV,
Excel, Parquet, JSON/JSONL, text) are supported via file input nodes.
For other systems, use or build a connector plugin rather than expecting every
integration to become part of the open core.

### What's the maximum dataset size?

Ciaren is designed for **small-to-medium datasets** (up to a few GB). Exact limits depend on your available RAM.

### Can I schedule flows to run automatically?

Yes. Ciaren has a built-in cron scheduler: attach a `Schedule` (cron
expression + timezone, optional engine) to a flow and it runs automatically. The
scheduler handles retries, catch-up for missed slots, overlap protection, and
auto-disable on repeated failures. See [Scheduling](/guide/scheduling). (For
heavier orchestration, you can still export the Python and run it with your own
scheduler.)

### Can I run flows via command line?

Ciaren ships a `ciaren` CLI for running the server and managing config
(`ciaren serve | init | info | check`, among others) — see the
[CLI reference](/guide/cli).
There isn't a "run this flow id" subcommand; to run a flow headlessly, either
call the REST API (`POST /api/flows/{id}/runs`) or export it as Python and run
that script:

```bash
python my_flow.py
```

## Data & Privacy

### Is my data secure?

Ciaren runs **locally on your machine** — there's no SaaS, no cloud uploads,
and no telemetry. Data only leaves your machine when *you* configure it to:
a SQL/Mongo connection talks to your database, S3/Azure/GCS nodes talk to
your storage, and, if you add a provider API key, the AI flow assistant sends
requests to that provider (it does not send dataset rows; see
[What leaves the server](/guide/flow-assistant#what-leaves-the-server)).
All of these use credentials you control.

Two honest caveats: Ciaren stores data unencrypted at rest, and it assumes a trusted local environment (no authentication by
default). Read the [security policy](https://github.com/ciaren-labs/Ciaren/blob/main/SECURITY.md)
and the [local-first trust model](/security/local-first-trust-model) before
using it with sensitive data.

### Can I see what Ciaren does with my data?

Yes! Export the Python code and read it. You'll see exactly what operations run on your data.

### Can I use Ciaren offline?

Yes! The editor, runs, scheduling and Python export work completely offline once
installed. The AI flow assistant is the exception: it needs network access to
the provider you choose.

### Where is my data stored?

By default, in a local SQLite database (`ciaren.db`). Uploaded files,
outputs, and previews are written under the data directory (`.data` by default).
You can configure PostgreSQL or MySQL via `CIAREN_DATABASE_URL` (use an async
driver).

## Features & Limitations

### What transformations are available?

The editor palette shows **72 built-in nodes**: 66 transformation nodes plus
file, SQL, and storage input and output nodes, including:

- Cleaning: drop/rename/select columns, fill/drop nulls, remove duplicates, filter rows, cast types, replace values, string ops, round, remove outliers
- Rows: sort, limit, sample
- Reshape, analytics & quality: calculated columns, group by + aggregate, join, union/concat, pivot, unpivot, rolling/window operations, date differences, and assertion nodes
- Charts: bar, line, area, scatter, pie, histogram, box plot, correlation heatmap — computed over full run data and stored on the run
- ML: train/test split, preprocessing, model training and evaluation nodes with optional MLflow tracking

[See full list →](/transformations/overview)

### Can I create custom transformations?

Yes, through plugins. A plugin can add a custom node to the editor palette,
execute it in previews/runs, and optionally export Python for it. Start with
[Build Your First Plugin](/plugins/first-plugin). For core contributions, you
can still add a built-in transformation to the backend engine.

### Can I join data from multiple sources?

A join node combines two datasets at a time. Chain multiple join nodes for more.

### Can I export as formats other than Python?

Ciaren exports Python — and for each flow it can generate the **pandas**,
**polars**, or **lazy polars** version, so you can use whichever library and
execution style you prefer.

### Does Ciaren support streaming data?

No. Ciaren is for local batch data workflows on files and databases.
Real-time streaming is not planned.

## Troubleshooting

:::info
Run `ciaren check` for a quick environment diagnostic. For API-level
debugging, the interactive docs at `http://localhost:8055/docs` let you inspect
requests and responses directly.
:::

### My changes aren't taking effect

Try:

1. Re-save the flow (`PUT /api/flows/{id}`) before running it
2. Restart the backend server if you changed code (or use `--reload`)

### Database connection fails

Check:

1. `CIAREN_DATABASE_URL` uses an **async** driver
   (`sqlite+aiosqlite://`, `postgresql+asyncpg://`, `mysql+aiomysql://`)
2. The database server is running (if using PostgreSQL or MySQL)
3. The matching async driver is installed (`asyncpg`, `aiomysql`)

The schema is created automatically when the server starts on a new database.
When you upgrade an existing database, run `ciaren db upgrade` first.

See [Installation Guide](/guide/installation#troubleshooting) for more.

### "Port already in use" error

The backend uses port 8055. If it is occupied:

```bash
ciaren serve --port 8001
```

### Preview isn't working

1. Ensure every node is connected (each transform needs an input edge)
2. Check each node's `config` is valid for its type
3. Verify your input file has headers

### Export doesn't work

1. Save the flow first (`POST`/`PUT /api/flows`)
2. Make sure the graph has a valid input node and connected edges
3. Call `POST /api/flows/{id}/export/python` and read the returned code

## Contributing

### How do I report a bug?

[Open an issue on GitHub](https://github.com/ciaren-labs/Ciaren/issues) with:

- What you expected to happen
- What actually happened
- Steps to reproduce
- Your system (OS, Python version, etc.)

### How do I suggest a feature?

[Open a discussion on GitHub](https://github.com/ciaren-labs/Ciaren/discussions) or [an issue](https://github.com/ciaren-labs/Ciaren/issues). For new connectors or product-specific integrations, start in Discussions and frame the idea as a plugin unless it exposes a core SDK gap.

### Can I contribute code?

Yes! See the [Contributing Guide](https://github.com/ciaren-labs/Ciaren/blob/main/CONTRIBUTING.md) for:

- How to set up development environment
- Code standards
- Testing expectations
- PR process

### Is Ciaren community-driven?

Ciaren is **built in the open** by a single maintainer today, and the goal is
for it to grow into a community project. Contributions, feedback, bug reports,
and plugins are all genuinely welcome — the direction is discussed publicly in
GitHub Discussions and Issues.

## More Questions?

- **[GitHub Discussions](https://github.com/ciaren-labs/Ciaren/discussions)** — Ask the community
- **[GitHub Issues](https://github.com/ciaren-labs/Ciaren/issues)** — Report bugs
- **[Troubleshooting Guide](/guide/troubleshooting)** — Common issues

---

Can't find your answer? [Open a discussion →](https://github.com/ciaren-labs/Ciaren/discussions)
