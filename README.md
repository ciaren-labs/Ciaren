<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="brand-assets/readme-banner-dark.svg">
    <img src="brand-assets/readme-banner-light.svg" alt="Ciaren wordmark on a dotted canvas beside a small flow: File Input feeds Filter Rows and Group By, which feed a Python node" width="800">
  </picture>
</p>

<h3 align="center">Pipelines you can see. Code you can keep.</h3>

<p align="center">
  Ciaren is an open-source visual ETL tool that runs on your machine. Drag nodes to
  load, clean, join, validate and model data, preview every step on your real rows,
  then export the flow as a plain <b>pandas</b> or <b>Polars</b> script, or a Jupyter notebook,
  that runs without Ciaren.
</p>

<p align="center">
  <a href="#quickstart"><b>Install in one line</b></a>
  · <a href="https://codespaces.new/ciaren-labs/Ciaren?quickstart=1">Try it in your browser</a>
  · <a href="https://ciaren.com/docs/latest/guide/quick-start">Quick start</a>
  · <a href="https://ciaren.com/docs/latest">Docs</a>
  · <a href="https://ciaren.com/docs/latest/guide/comparison">vs KNIME, Alteryx and Flowfile</a>
  · <a href="docs/guide/flow-assistant-quick-start.md">AI quick start</a>
  · <a href="https://ciaren.com/docs/latest/plugins/overview">Plugins</a>
  · <a href="https://github.com/ciaren-labs/Ciaren/discussions">Discussions</a>
  · <a href="CONTRIBUTING.md">Contributing</a>
</p>

<p align="center">
  <a href="https://pypi.org/project/ciaren/"><img alt="PyPI" src="https://img.shields.io/pypi/v/ciaren.svg"></a>
  <a href="https://github.com/ciaren-labs/Ciaren/actions/workflows/backend-tests.yml"><img alt="Backend Tests" src="https://github.com/ciaren-labs/Ciaren/actions/workflows/backend-tests.yml/badge.svg"></a>
  <a href="https://github.com/ciaren-labs/Ciaren/actions/workflows/frontend-tests.yml"><img alt="Frontend CI" src="https://github.com/ciaren-labs/Ciaren/actions/workflows/frontend-tests.yml/badge.svg"></a>
  <a href="https://github.com/ciaren-labs/Ciaren/actions/workflows/docker.yml"><img alt="Docker" src="https://github.com/ciaren-labs/Ciaren/actions/workflows/docker.yml/badge.svg"></a>
  <a href="LICENSE"><img alt="License: AGPL-3.0" src="https://img.shields.io/badge/License-AGPL--3.0-blue.svg"></a>
  <a href="backend/app/plugin_api/"><img alt="Plugin API: Apache-2.0" src="https://img.shields.io/badge/Plugin%20API-Apache--2.0-green.svg"></a>
  <img alt="Python 3.12+" src="https://img.shields.io/badge/Python-3.12%2B-blue">
  <a href="https://github.com/ciaren-labs/Ciaren/issues?q=is%3Aissue+is%3Aopen+label%3A%22good+first+issue%22"><img alt="Good first issues" src="https://img.shields.io/github/issues/ciaren-labs/Ciaren/good%20first%20issue?label=good%20first%20issues&color=7c3aed"></a>
  <a href="https://github.com/ciaren-labs/Ciaren"><img alt="GitHub stars" src="https://img.shields.io/github/stars/ciaren-labs/Ciaren?style=social"></a>
</p>

<p align="center">
  <a href="https://ciaren.com/#ciaren-launch-film">
    <picture>
      <source media="(prefers-reduced-motion: reduce)" srcset="docs/public/screenshots/ciaren-launch-poster.jpg">
      <img src="docs/public/screenshots/ciaren-launch-preview.gif" alt="" width="800">
    </picture>
    <br>
    Watch the 30-second Ciaren launch film
  </a>
</p>

```bash
uvx ciaren serve        # or: python -m pip install ciaren && ciaren serve
```

Open `http://localhost:8055`, then **Projects -> Demo**: sample datasets and
working flows are seeded on first start. No account or model API key is needed. The
[manual quick start](https://ciaren.com/docs/latest/guide/quick-start) builds a
first flow in five minutes, and the [Quickstart](#quickstart) lists pip, Docker,
Codespaces and source installs.

Ciaren runs on a single machine for small and medium data and is v0.x, so pin a
version for anything you depend on.

> **Optional:** describe a flow in plain language and the
> [Flow assistant](#ai-flow-assistant-optional) drafts the nodes for you to
> review. It uses your own provider key, dataset rows are never sent, and nothing
> is saved until you approve it.

## Why It Feels Different

| You get | Why it matters |
| --- | --- |
| **Visual workflow building** | Design pipelines faster than writing every dataframe step by hand. |
| **Live node previews** | Inspect data samples and schema changes before running the full flow. |
| **Clean Python export** | Generate standalone pandas, Polars, or lazy Polars scripts you can review and run outside Ciaren. |
| **Local-first execution** | SQLite works out of the box, and your data does not need to leave your machine. |
| **Data engineering + ML** | Ingest, clean, validate, engineer features, train, evaluate, predict, and export from one canvas. |
| **Plugin-first architecture** | Add custom nodes, connectors, and ML model types outside core. Engine, exporter, and validator extension points are defined for later releases. |
| **Prompt-to-flow assistant** | Describe a pipeline, review the proposed nodes and connections, then apply, edit and run them. Bring your own provider API key. |

Ciaren is not a hosted no-code black box. Every node maps to understandable
dataframe behavior, every run leaves inspectable results, and every flow can
become code.

## Quickstart

One install starts the API, scheduler and web UI. The wheel bundles the React
editor, so there is no separate frontend package.

| Route | Gets you | Assistant key |
| --- | --- | --- |
| `uvx ciaren serve` | Latest PyPI release | Saved on the Connections page |
| `pip install ciaren` | Latest PyPI release | Saved on the Connections page |
| GitHub Codespaces | Latest PyPI release | [Server-managed key](docs/guide/flow-assistant.md#server-managed-keys) |
| Docker image | Latest release, or the checked-out source with Compose | [Server-managed key](docs/guide/flow-assistant.md#server-managed-keys) |
| Source checkout (below) | The current source | Saved on the Connections page |

### Run With uv (One Line)

```bash
uvx ciaren serve
```

[uv](https://docs.astral.sh/uv/getting-started/installation/) installs the latest
PyPI release in a cached environment and starts it. Ciaren needs Python 3.12+;
if your machine has no compatible Python, uv downloads one for you. Data is
stored in the directory where you run the command, as with a pip install.

Open `http://localhost:8055`, then open **Projects -> Demo**. The first start
seeds sample datasets and working example flows, so you can preview, run, and
export something real before uploading your own data.

### Install From PyPI

```bash
python -m pip install --upgrade pip
python -m pip install ciaren
ciaren serve
```

For repeatable evaluation, pin the release version:

```bash
uvx ciaren@0.6.0 serve
python -m pip install "ciaren==0.6.0"
```

### Try Ciaren in your browser

[![Open in GitHub Codespaces](https://github.com/codespaces/badge.svg)](https://codespaces.new/ciaren-labs/Ciaren?quickstart=1)

Opens the Ciaren editor with the demo project in about two minutes, on your
free GitHub Codespaces hours. Nothing to install.

### Run With Docker

```bash
docker run -p 127.0.0.1:8055:8055 -v ciaren-data:/data ghcr.io/ciaren-labs/ciaren
```

Release images for `linux/amd64` and `linux/arm64` are published to GHCR
starting with 0.6.0. To run the checked-out source instead:

```bash
git clone https://github.com/ciaren-labs/Ciaren.git
cd Ciaren
docker compose up --build
```

Open `http://localhost:8055`. `docker run` keeps data in the `ciaren-data` volume;
Compose prefixes the project name, so the checkout keeps it in `ciaren_ciaren-data`. A container has no OS keychain, so give the
assistant its provider key through a server secret instead of the Connections
page. See [Deployment and credentials](docs/guide/flow-assistant.md#deployment-and-credentials).

### Run From Source

Use this path to run unreleased changes or to contribute to the backend,
frontend, docs, or plugin SDK.

Requirements: Python 3.12+, Git, and Node.js 22.22.2+ (22.x), 24.15.0+ (24.x), or 26+.
CI checks each supported minimum and the current Node 22 release.

```bash
git clone https://github.com/ciaren-labs/Ciaren.git
cd Ciaren/backend

python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate

pip install -e .
ciaren serve
```

In a second terminal:

```bash
cd Ciaren/frontend
npm install
npm run dev
```

Open `http://localhost:5173` for the live development frontend. The backend API
and Swagger docs stay on `http://localhost:8055`.

## What You Can Build

![Ciaren editor with a canvas of connected nodes and a live data preview table](docs/public/screenshots/editor-data-preview.png)

- **Input and output:** CSV, TSV, Excel, Parquet, JSON/JSONL, text, SQL
  databases, S3, GCS, and Azure Blob.
- **Cleaning:** drop/fill nulls, remove duplicates, rename/select/drop columns,
  cast types, replace values.
- **Transformation:** filters, joins, group by, aggregate, calculated columns,
  maps, pivots, windows, sorting, sampling.
- **Data quality:** assert not-null, unique, value ranges, row count,
  expressions, and allowed values.
- **Machine learning:** split, train, cross-validate, predict, evaluate,
  feature engineering, importance, and MLflow tracking.
- **Operations:** run history, scheduling, REST API, CLI, webhook trigger, and
  Python SDK.

## Exported Code Is the Escape Hatch

Every flow exports to a standalone Python script (pandas, eager Polars, or
lazy Polars), so the visual pipeline never traps your logic.

To see exported code without installing Ciaren, [audit five orders against a product catalog](examples/orders-audit/README.md) in pandas or Polars, then import the same flow on the canvas.

A simple read -> clean -> aggregate -> write flow can export to code like this:

```python
import polars as pl

df_1 = pl.read_csv("sales.csv")
df_1 = df_1.drop_nulls(subset=["amount"])
df_1 = df_1.group_by(["region"]).agg([pl.col("amount").sum().alias("amount")])
df_1.write_csv("summary.csv")
```

The same flow can also export pandas or lazy Polars variants where supported,
and each variant can be downloaded as a Jupyter notebook (`.ipynb`). That makes Ciaren useful for prototyping, teaching, code review, and migration
from visual exploration into normal Python projects.

## AI Flow Assistant (Optional)

![A Ciaren user asks to join orders and customers, filter and aggregate revenue, and produce a chart and CSV. They review the proposed workflow, apply it to the canvas, and run it to see the revenue chart.](brand-assets/assistant-build.gif)

One request asks for the whole flow: join orders and customers, keep completed 2025 orders, sum revenue by region and month, chart it and write a CSV. The assistant proposes every step in the chat, and nothing changes until you apply. The recording uses synthetic CSVs. [Watch it and the Diagnose recording on ciaren.com](https://ciaren.com/), or [try the shipping cost example](examples/shipping-regression/README.md).

To use the assistant, add a provider key under **Connections → Assistant API
keys** and open a flow. See the [AI quick start](docs/guide/flow-assistant-quick-start.md).

### From a prompt to a running pipeline

1. **Describe.** Open a flow, choose **Assistant → Build**, and write the result you want in your own words, for example "join orders with customers, compute revenue per country and chart it" or "train a random forest with 5-fold cross validation and show feature importance". On an empty canvas, first pick the project dataset (and optionally a second one to join). On an existing flow, the assistant works from its input.
2. **Review.** The assistant looks up node settings in the installed catalog, reads column types, edits a working copy of the flow and validates it. A draft it could not finish checking within its limits is marked as not checked. You see the nodes, every changed setting and the connections.
3. **Apply and save.** Nothing changes until you choose **Apply and save**. A saved proposal is a normal flow, and **Activity** can preview and reverse a saved assistant change.
4. **Edit.** The result is ordinary nodes on the canvas. Change a setting, add a node or rewire anything by hand, exactly as in a flow you built yourself.
5. **Run and export.** Choose **Run** to execute locally with pandas or Polars. The assistant never runs a pipeline for you. Export the flow as standalone pandas, Polars or lazy Polars Python, or as a Jupyter notebook.

**What it can propose.** File inputs from your project's datasets and file outputs. Cleaning, joins and concatenation, group by, pivot, unpivot and window steps. Data-quality assertions and the eight chart nodes. Machine learning: split, scaling, encoding, feature selection, classifiers and regressors, training, clustering, predict, evaluate, cross-validate and feature importance. It can also **Diagnose** a failed run and propose a repair, and answer questions from the bundled guides with a source link.

**What it cannot do.** It does not write Python Transform nodes, SQL or cloud-storage connectors, plugin nodes or forecasting models, and it cannot change data connections, credentials or file paths. Add those in the editor. A request it cannot meet ends with an explanation instead of a proposal. Complete flows need a model with tool calling, which covers the listed OpenAI, Anthropic, DeepSeek, Google Gemini and AWS Bedrock models. The listed OpenCode Console models use guided plans in Ciaren.

**Your key, your provider.** Add an API key under **Connections → Assistant API keys** for OpenAI, Anthropic, DeepSeek, OpenCode Console, Google Gemini or AWS Bedrock (US). Ciaren stores it in the OS keychain. By default the provider receives your request text, node types, wiring, column types and profile counts (rows, nulls, distinct values). Dataset rows are never sent, and column names are shared only when you opt in for a request. The provider can bill you for calls. Details are in the [assistant guide](docs/guide/flow-assistant.md).

Start with the [AI quick start](docs/guide/flow-assistant-quick-start.md), browse [20 tested prompts and the flows they built](docs/guide/flow-assistant-examples.md), or read an assistant-built [Join diagnosis and reversal](docs/guide/flow-assistant.md#walkthrough-recover-a-missing-order). To drive Ciaren from your own agent, try the [read-only SDK example](docs/guide/external-agent.md).

## How It Compares

| If you use… | Ciaren gives you… |
| --- | --- |
| **Jupyter notebooks or pandas scripts** | The same dataframe code, but built as a repeatable, previewable, schedulable flow. |
| **KNIME or Alteryx** | KNIME saves workflows as `.knwf` files and Alteryx as `.yxmd` files. Ciaren exports each flow as a pandas or Polars script that runs without Ciaren, and Alteryx is commercial while Ciaren is free and open source. |
| **Flowfile** | The closest open-source tool, built on Polars, also exports Polars scripts. Ciaren exports the same flow to pandas or Polars, and its ML nodes train scikit-learn models with MLflow tracking. |
| **Airflow, dbt, or Spark** | A lightweight, single-machine option for small and medium datasets, with no cluster or warehouse to set up. Ciaren does not replace these tools at scale. |

Read the full [comparison with notebooks, orchestrators, and visual ETL tools](https://ciaren.com/docs/latest/guide/comparison).

## Built for Extension

Ciaren's open core stays focused on the shared workflow platform. Specialized
integrations should usually be plugins, not one-off patches to core.

| Extension point | Examples |
| --- | --- |
| **Nodes** | Custom transforms, validators, AI-assisted steps, domain-specific operations |
| **Connectors and storage** | Internal APIs, SaaS tools, warehouses, object stores, document databases |
| **Model providers** | Local models, scikit-learn estimators, organization-specific training logic |
| **Execution engines** | Alternative dataframe engines and future runtime targets |
| **Exporters** | Code targets, deployment bundles, validation reports |

Plugins can be packaged as `.ciarenplugin` files, signed, inspected, installed,
enabled, disabled, and distributed independently.

Start here:

- [Plugins Overview](https://ciaren.com/docs/latest/plugins/overview)
- [Build Your First Plugin](https://ciaren.com/docs/latest/plugins/first-plugin)
- [Plugin API Reference](https://ciaren.com/docs/latest/plugins/api-reference)

## Who It Is For

- **Data analysts:** clean, reshape, validate, and export datasets without
  writing every step by hand.
- **Data engineers:** prototype repeatable local pipelines, inspect generated
  code, then automate with CLI/API/SDK workflows.
- **Python learners:** see how visual dataframe operations become pandas and
  Polars code.
- **ML practitioners:** try lightweight ML flows with local MLflow tracking.
- **Plugin authors:** ship custom nodes, connectors, and ML model types
  without maintaining a fork.
- **Open-source contributors:** help polish the editor, execution engine,
  transformations, docs, tests, and plugin SDK.

## Documentation

- [AI quick start](docs/guide/flow-assistant-quick-start.md) - register a key,
  build a flow from a prompt, and reverse a saved change.
- [Flow assistant guide](docs/guide/flow-assistant.md) - what it can build,
  providers, privacy, limits, and activity history.
- [Installation](https://ciaren.com/docs/latest/guide/installation) - PyPI, Docker,
  source installs, extras, and troubleshooting.
- [Manual quick start](https://ciaren.com/docs/latest/guide/quick-start) - build
  your first flow by hand in five minutes.
- [Demo Project & Tutorials](https://ciaren.com/docs/latest/guide/demo-project) - walk
  through the seeded example flows.
- [Examples](https://ciaren.com/docs/latest/examples/sales-analysis) - end-to-end
  workflow walkthroughs.
- [Machine Learning Quick Start](https://ciaren.com/docs/latest/guide/ml-quickstart) -
  train and evaluate a model on the canvas.
- [Plugin Guide](https://ciaren.com/docs/latest/plugins/first-plugin) - build your
  first plugin.
- [Roadmap](https://ciaren.com/docs/latest/guide/roadmap)
- [Security](SECURITY.md)
- [Contributing](CONTRIBUTING.md)

## Optional Extras

The base install includes the core app, pandas, Polars, scikit-learn models,
MLflow tracking, and the bundled web UI.

Install extras only when you need specific drivers or optional model families:

```bash
python -m pip install "ciaren[postgres]"
python -m pip install "ciaren[s3]"
python -m pip install "ciaren[ml]"        # XGBoost and LightGBM choices
python -m pip install "ciaren[signing]"   # plugin signing support
```

On a desktop install, the OS keychain is the **recommended** way to hold
database and API secrets and the assistant's provider keys: the connection form
(and the `ciaren secret set` command) stores the value in your OS keychain (Windows Credential Manager,
macOS Keychain, or Secret Service on Linux), and the connection keeps only a
`keyring:NAME` reference. Ciaren never writes the secret to its database.
Without the extra, connections still work with environment-variable
(`env:`/`PG_PASSWORD`) or secret-file (`file:/run/secrets/...`) references.

The separate `ciaren-client` package is only for scripts that need to call a
running Ciaren server. It is not required to use the visual app.

## Contributing

Ciaren is early, and useful contributions are welcome: reproducible bugs,
example flows, docs improvements, transformation nodes, plugin SDK improvements,
frontend workflow polish, tests, and focused core fixes.

The open core is intentionally lightweight. New niche databases, SaaS products,
internal APIs, proprietary storage systems, and organization-specific model
logic should normally be built as plugins. If the SDK blocks that work, open an
SDK-focused issue or discussion.

Start with [CONTRIBUTING.md](CONTRIBUTING.md), then pick a
[good first issue](https://github.com/ciaren-labs/Ciaren/issues?q=is%3Aissue+is%3Aopen+label%3A%22good+first+issue%22)
or a [help wanted](https://github.com/ciaren-labs/Ciaren/issues?q=is%3Aissue+is%3Aopen+label%3A%22help+wanted%22)
issue; each one lists the files to touch and the acceptance criteria. Questions and ideas can go to
[GitHub Discussions](https://github.com/ciaren-labs/Ciaren/discussions), and
reproducible bugs or focused feature requests can go to
[GitHub Issues](https://github.com/ciaren-labs/Ciaren/issues).

## Security

Review exported Python code, test flows before using important data, and add
appropriate operational controls before using Ciaren in sensitive or critical
environments. If you enable the AI assistant, its requests go to the provider
you choose; the [assistant guide](docs/guide/flow-assistant.md#what-leaves-the-server)
lists exactly what is sent.

Please report vulnerabilities using the process in [SECURITY.md](SECURITY.md).

## Licensing

- **Ciaren Core:** AGPL-3.0-only.
- **Public Plugin API / SDK:** Apache-2.0.
- **Plugins:** may use their own compatible license, depending on the plugin
  author and distribution model.
- **Future cloud or hosted services:** not necessarily covered by this open
  source repository license.

In plain language: using Ciaren (locally or self-hosted inside your
organization) does not obligate you to open-source anything, your flows and
exported Python are yours, and the Apache-2.0 SDK means plugin authors choose
their own license. And a standing commitment: **capabilities that ship in the
open core stay in the open core**: commercial offerings, if they ever exist,
add on top rather than carving features out.

See [LICENSE](LICENSE), [NOTICE](NOTICE), and [LICENSES/](LICENSES/) for the
complete license texts and notices, and the
[licensing FAQ](https://ciaren.com/docs/latest/faq) for common questions.

## Citation

If Ciaren is useful in your research, teaching, or writing, please cite it
using the metadata in [CITATION.cff](CITATION.cff) (GitHub's "Cite this
repository" button on the repo sidebar generates APA/BibTeX from the same
file):

```bibtex
@software{ciaren,
  author  = {Arenas, Rodrigo},
  title   = {Ciaren},
  url     = {https://github.com/ciaren-labs/Ciaren},
  license = {AGPL-3.0-only},
  version = {0.6.0},
  date    = {2026-12-09}
}
```

## Related Projects

Other open-source projects by the same author:

- [scikit-link](https://github.com/rodrigo-arenas/scikit-link): machine learning on
  multiple related tables with the scikit-learn API.
- [Sklearn-genetic-opt](https://github.com/rodrigo-arenas/Sklearn-genetic-opt):
  hyperparameter tuning and feature selection for scikit-learn.
- [pyworkforce](https://github.com/rodrigo-arenas/pyworkforce): queuing,
  scheduling, rostering and optimization tools for workforce management.

## Project Status

- Latest release: `0.6.0` (first public release was `0.1.0`); see the
  [CHANGELOG](CHANGELOG.md) for what's included and for breaking changes.
- Pin a version in production and read the changelog before upgrading.

Made for data practitioners who value local workflows, transparent execution,
and Python they can actually read.
