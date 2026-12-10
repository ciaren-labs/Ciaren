---
title: Changelog
description: Release notes for Ciaren, the visual ETL and ML workflow builder. Notable additions, changes, and fixes in each release, mirrored from CHANGELOG.md.
search: changelog release notes history version
---

> This page mirrors the [`CHANGELOG.md`](https://github.com/ciaren-labs/Ciaren/blob/main/CHANGELOG.md) at the root of the repository.

All notable changes to Ciaren will be documented in this file.

Ciaren follows the spirit of [Keep a Changelog](https://keepachangelog.com/)
and uses semantic versioning. Until the first stable release (`1.0.0`),
breaking changes may still happen between `0.x` releases.

## [Unreleased]

### Fixed

- **Bin Column no longer uses Polars' deprecated `cut` and `qcut`.** Polars 2.0
  deprecated both, so exported Polars scripts warned and would break once they
  are removed. The Polars engine and export now build the same right-closed
  `(a, b]` bins from comparisons that work on every supported Polars version,
  with the same edges and labels. Default labels now write edges of magnitude
  at least 1e16 or below 1e-5 in exponent notation, and a tied 17th
  significant digit can round the other way. Polars NaN values are treated as
  null and leave the quantile edges unchanged, as in Polars 2.x; Polars 1.x
  counted them as data or failed. An equal-width bin of a column with a single
  distinct value now widens the range by 0.1% like the pandas engine and lands
  in the middle bin, instead of failing. Infinite values that leave an edge
  undefined still fail, with a binColumn message.

## [0.6.0] - 2026-12-09

This release publishes a Docker image for every release tag, hardens the local
API, plugin installs, connectors and exports, and turns off MLflow usage
telemetry. No database upgrade is needed. A deployment reached by a non-local
hostname without `CIAREN_API_TOKEN` must list that hostname in
`CIAREN_TRUSTED_HOSTS`; see the upgrade note under Security.

### Added

- Both Python SDK clients can import an exported or versioned flow document,
  read saved assistant activity, set upload dialects and Excel sheets, and
  require a saved revision when updating or running a flow. Webhook callers
  can reuse a delivery's idempotency key when retrying.
- **Docker image on GHCR.** Each release tag publishes a `linux/amd64` and
  `linux/arm64` image to `ghcr.io/ciaren-labs/ciaren` under its version tag,
  and final releases also move `latest`, so
  `docker run -p 127.0.0.1:8055:8055 -v ciaren-data:/data ghcr.io/ciaren-labs/ciaren`
  needs no checkout. `docker compose up` pulls that image and builds the
  checkout when it cannot; `CIAREN_IMAGE_TAG` pins a release.

### Changed

- The install docs and README lead with `uvx ciaren serve`, which runs the
  latest release in one line and lets uv download Python 3.12+ when needed. The
  README now opens with the canvas, previews and code export, and presents the
  Flow assistant as optional.

### Fixed

- The Python SDK applies ETL and ML catalog filters, preserves explicit
  dataset version numbers, accepts integer model versions when assigning
  aliases, and reports a server-side log wait timeout as `TimeoutError`.
  Its response annotations now match the API for cancelled runs, schedule
  state, upload options, connections and run drift.

- **Diagnose column fix.** When the missing column is a column setting of the
  failing node, submitting the Build request that **Use** *column* fills in no
  longer calls the model. Ciaren proposes the change itself, and the proposal
  changes only that setting. A tool-calling model could rebind columns in other
  nodes too.
- **Named SQL and storage outputs.** A `dataset_name` on an SQL or storage
  output now registers the run's copy as a Parquet dataset. Before, the copy
  was read as CSV, so registration failed and the run only logged a warning.
- **PyPI project page.** Every relative link and image in the package
  description now points to GitHub, so the README images, changelog, license
  and contributing links work on pypi.org.

### Security

- MLflow's usage telemetry is off by default, so Ciaren sends nothing to
  MLflow's servers. Set `MLFLOW_DISABLE_TELEMETRY=false` to turn it back on.
- MLflow now requires 3.18.0 or later (CVE-2026-53995). The frontend moves to
  React Router 7, which fixes open-redirect and ReDoS advisories with no 6.x
  patch, and its lock file picks up patched cross-spawn, minimatch, Vitest and
  typescript-eslint releases.
- **Local API ingress checks.** Without `CIAREN_API_TOKEN`, every `/api` request,
  reads included, must carry a `Host` header for a local hostname or one listed
  in `CIAREN_TRUSTED_HOSTS`; state-changing browser requests also need a trusted
  `Origin`. Token, webhook-secret and request-size checks run before the body
  is read, and streamed bodies are capped at the upload limit. Docker Compose
  publishes the port on `127.0.0.1` only. **Upgrade note:** a deployment reached
  by a non-local hostname without a token must add that hostname to
  `CIAREN_TRUSTED_HOSTS`.
- **Plugin installs.** Approval survives an update only when both installs
  verify as `trusted` with the same key and public-key fingerprint. Package
  archives reject duplicate and aliased names before extraction, installs stage
  and roll back atomically, and a client can no longer override
  `CIAREN_REQUIRE_TRUSTED_PLUGINS=true`. A pinned installation fails closed when
  its files cannot be verified, and `.pyw` modules count as code in its digest.
- **Exports and outputs.** New Excel workbooks store text that looks like a
  formula or URL as literal text, and exported scripts and notebooks keep
  user-supplied names and metric labels inside comments and strings.
- **Connectors and MLflow.** The private-host guard blocks every non-global
  address and refuses percent-encoded, non-ASCII and malformed hosts before any
  DNS lookup, and with `CIAREN_CONNECTOR_BLOCK_PRIVATE_HOSTS=true`
  MLflow tracking and registry URIs must pass it, with HTTP redirects disabled.
  SQL connections refuse options that redirect the connection or touch local
  files, such as `local_infile`, `Failover_Partner`, `FILEDSN`, `SAVEFILE` and
  Snowflake proxy settings, and the SQL Server `driver` option must name an
  installed ODBC driver.
- **Runs and deletes.** Starting a run, deleting a flow and purging datasets
  are serialized, so a delete can no longer remove inputs of a run that is
  starting. `ciaren db upgrade` adopts a database without migration history only
  when its existing tables match the current models, constraints included.

## [0.5.0] - 2026-11-29

This release diagnoses failed runs on the Flow assistant panel, shows what each
reply spends, lowers what a turn costs, and exports machine learning flows as
plain scikit-learn code. It removes the hidden single-format file nodes. No
database upgrade is needed.

### Added

- **Run diagnosis card.** Diagnose reads a failed run's stored node results,
  names the failing node, the missing column and the closest match, and offers
  a fix scoped to that step. Advice is limited to what the run actually read.

- **Assistant usage shows cached and reasoning tokens.** Every reply, including
  one that ends without a change, lists its provider calls, input tokens with
  the part read from the provider's prompt cache, and output tokens with the
  part spent on reasoning, when the provider reports them. The panel also shows
  the total for the conversation.

### Changed

- **Exported ML code reads like hand-written scikit-learn.** A split, train and
  predict flow exports as one `ColumnTransformer` and one `Pipeline`, with
  names such as `df_train`, `df_test`, `features`, `model` and
  `df_predictions`, and Polars exports convert to pandas once instead of at
  every step. Results are unchanged.
- **Assistant turns cost less.** A successful edit is validated on the spot, so
  a turn can finish without a separate validation call; a wrong column is
  refused with the columns the step can use; and the node catalog leads the
  first message so prompt caches reuse it across turns. Anthropic tool turns
  now request prompt caching. On a DeepSeek build, change and guide session the
  assistant made 7 to 9 provider calls with 41k to 55k input tokens, down from
  18 calls and 121k.

### Removed

- **Single-format file nodes.** The hidden `csvInput`, `excelInput`,
  `parquetInput`, `jsonInput`, `textInput`, `csvOutput`, `excelOutput` and
  `parquetOutput` nodes are gone; **File Input** and **File Output** cover the
  same formats. A saved flow that still contains one opens, but validation
  names the node and points to its replacement, so it no longer runs or
  exports until you swap it.

### Fixed

- **A trained model gets its own variable in exported code.** When Train was
  the only step reading its input, the export assigned the model to the
  training frame's variable and then indexed it as a frame, so the script
  failed.
- **Run comparison skips nodes that did not run**, and an empty flow shows as
  neutral instead of a red error count.
- **Assistant changes stay reversible after an editor save.** The editor writes
  the pandas engine into a flow that had none on its next save, which made every
  earlier assistant change in **Assistant Activity** impossible to reverse.
- **Guide answers, structural diagnoses and single-call plans report their
  usage** and count toward the hourly token budget
  (`CIAREN_ASSISTANT_TOKENS_PER_HOUR`), like agent turns.

## [0.4.0] - 2026-11-28

This release adds the Flow assistant, which builds and repairs flows from a
plain-language request with your own provider API key, and drops the alpha
label. OS keychain support is now part of the base install. Back up
the database and run `ciaren db upgrade` before starting 0.4.0 on an existing
installation.

### Added

- **Flow assistant** (off until you add a provider key) proposes flows and
  repairs from a plain-language request, answers questions from the bundled
  guides and diagnoses a failed run. It works through server-side tools against
  the installed node catalog and validates each draft, marking one it could not finish checking. Nothing
  is saved until you choose **Apply and save**, and it never runs a flow. See
  the Flow assistant guide.
- **Assistant API keys** are managed on **Connections**, stored in the OS keychain
  with OpenAI, Anthropic, DeepSeek, OpenCode Console, Google Gemini and AWS
  Bedrock (US) providers. Gemini takes an AI Studio API key; Bedrock takes a
  Bedrock bearer API key and uses US inference profiles from N. Virginia. The
  model picker offers GPT-6 and Claude 5 models. Server operators can instead use `CIAREN_ASSISTANT_*` environment variables or a
  secret file, and turn the assistant off with `CIAREN_ASSISTANT_ENABLED=false`.
- **Assistant Activity** lists confirmed assistant changes per flow and can
  preview and confirm a reversal that keeps unrelated later edits. Run
  `ciaren db upgrade` on existing installations before starting the new version.
- **Flow revision checks**: `PUT /api/flows/{id}` and `POST /api/flows/{id}/runs`
  accept `expected_revision` and return `409` when the saved flow has changed.

### Changed

- **OS keychain support ships in the base install.** `keyring` is now a
  dependency, so `pip install ciaren` can save assistant API keys and
  `keyring:` connection secrets without an extra. `ciaren[keyring]` still
  installs and is kept for existing commands.
- **Ciaren is no longer labelled alpha.** The packages declare
  `Development Status :: 4 - Beta`, and the README and docs drop the alpha
  notices. Versioning is unchanged: pin a version and read this changelog before
  upgrading.

### Fixed

- **`ciaren-plugin enable` rejects an unknown plugin id.** A typo printed a
  success message and recorded approval for an id that no installed plugin
  provides; the command now exits with an error, as the API returns 404.
  `disable` still accepts any id, so it can switch off a plugin that fails to load.
- **Importing a versioned `.flow` document keeps its name.** The flow takes
  `project.name` and `project.description` from the document instead of
  becoming "Imported flow".
- **A parameter in a File Output name exports as working code.** A name such as
  `sales_{{ run_date }}` exported as a quoted string that contained the code, so
  the script wrote a file with that literal name. It now writes
  `sales_2026-06.csv`.
- **Group By Aggregate keeps rows with a missing key.** On pandas, rows whose
  group key is empty now form their own group, as they already did on Polars,
  instead of dropping out of the totals. The pandas export adds `dropna=False`.
- **Filter by Expression keeps running when a value is missing.** A comparison
  against a null, such as `age >= 0` on a row whose age could not be converted,
  drops that row on pandas as it already did on Polars, instead of failing the
  run. The pandas export uses the same rule.
- **The flow assistant reads Excel and other non-CSV datasets.** A File Input it
  adds takes the file type from the dataset, so a request on an `.xlsx` upload no
  longer ends with "the input dataset is unavailable".

## [0.3.1] - 2026-10-12

This release improves Python export parity and the documentation for both
engines. Existing flows keep their configuration; corrected exports can change
results that previously differed from a Ciaren run.

### Added

- **Semi and anti joins** select matching or nonmatching left-hand rows without
  adding right-hand columns (#198).
- **Cumulative product** is available in Window Function (#208).
- **Runnable pandas and Polars references** cover input/output formats, SQL,
  row and column transformations, combining data, windows and ML workflows.
  The ML guides explain training, model persistence, prediction and evaluation.
- **Text-cleaning recipes and troubleshooting** show how to split irregular
  fields, choose fallback values and diagnose missing generated columns.

### Fixed

- **pandas Split Column exports** preserve missing split parts and requested
  output columns when rows have fewer delimiters (#231).
- **Polars exports** match runtime duplicate counts for Assert Unique (#235),
  preserve aggregation group order (#236), and handle optional/fractional
  Assert Range bounds without truncating them (#238).
- **ML exports** preserve model definitions and preprocessing (#239), explain
  the model-definition requirement in Cross Validation errors (#240), and
  honor prediction batch sizes, including nullable features (#241).
- **Text input exports** preserve UTF-8, blank lines and boundary whitespace.
- **Icon-only editor controls** have accessible labels (#230).
- **Documentation checks on Windows** invoke npm tooling correctly (#232).
- **Python dependency security floors** apply to pip installs as well as the
  development lockfile, excluding affected multidict, urllib3, Werkzeug and
  Pillow releases from the existing MLflow dependency stack.

### Changed

- **Release validation** runs the complete backend inventory in disposable
  module processes, combines coverage and blocks PyPI publication until the
  full OS/Python matrix and both package builds pass.
- **Frontend tooling** uses Vite 8 with verified vendor chunks; installed
  packages continue to bundle the editor. Tailwind 4 removes an unpatched
  dependency chain while retaining the purple theme and keyboard focus styles.
- **Documentation dependencies** use patched Vite and source-map packages.
  The docs audit now blocks high-severity advisories, matching the editor.
- **Documentation navigation and metadata** use specific descriptions,
  current capability notes and examples that distinguish runtime safeguards
  from ordinary exported Python. The roadmap describes alpha limitations.
- **Codespaces opens the editor directly.** The dev container builds from a
  slim image with the expired Yarn apt source removed (the old setup fell back
  to a recovery container without Ciaren), installs the released package from
  PyPI onto the `/workspaces` volume, starts Ciaren in the terminal when the
  editor attaches, and opens it in a new browser tab. The README puts the "Try
  it in your browser" button right under the tagline.

## [0.3.0] - 2026-09-25

Notebook export, run drift, CSV dialect detection for storage inputs, and a
way to try Ciaren in the browser with GitHub Codespaces. There are no breaking
changes. The polars `pivot` count fix changes results where the values column
has nulls, so the engines now agree.

### Added

- **Try Ciaren in GitHub Codespaces.** The repository ships a dev container,
  and the README's "Open in GitHub Codespaces" badge opens the editor with the
  Demo project in your browser, with nothing to install. The server trusts
  exactly the codespace's forwarded URL through `CIAREN_CORS_ORIGINS`, so the
  cross-site request guard stays on. The installation guide covers it.
- **`ciaren serve` asks for a GitHub star.** One static line after the app URL.
  It makes no network call and records nothing.
- **Jupyter notebook export.** The code export dialog can download each engine
  variant (pandas, polars, lazy polars) as a `.ipynb` notebook, and
  `POST /api/flows/{flow_id}/export/python?include_notebooks=true` returns them
  in the new `notebook`, `notebook_polars`, and `notebook_polars_lazy` fields
  (`null` unless requested). Cells split only between top-level statements, so
  every cell runs on its own. The notebook exporters are listed in
  `GET /api/catalog/exporters`, and the Python client's `export_flow_python`
  takes `include_notebooks`. Thanks to @tusharui.
- **Run drift.** The run detail page shows a "Since last run" panel: per-node
  row-count change and added or removed columns compared with the previous run
  of the same flow, plus nodes added or removed when the graph changed (#142).
  Thanks to @tusharui.
- **CSV dialect detection for storage inputs.** CSV files read from a local
  folder, S3, GCS, or Azure Blob connection now get the same delimiter,
  encoding, and decimal detection as dataset uploads. The node panel shows the
  detected values, and a delimiter, encoding, or decimal set in the node config
  still wins (#200).
- **Recently used nodes.** The node palette shows the last five node types you
  placed when the search box is empty (#191).
- **`lstrip` and `rstrip`** operations on the String transform node (#188).
  Thanks to @rashmeetchhabra12.
- **Validator example plugin** in `examples/plugins/validator-plugin/`, a
  data-quality node between the Hello and MLP Classifier examples (#120).
  Thanks to @tusharui.

### Fixed

- **`pivot` with `aggfunc="count"`** now counts non-null values on polars, so
  the pandas and polars engines and their exported code agree when the values
  column has nulls (#143). Thanks to @tusharui.
- Transformation validation messages follow one documented format (#119).
  Thanks to @tusharui.
- An S3 error without a response object returned HTTP 500 instead of the
  scrubbed connector error (#200).

### Changed

- Contributions no longer need a DCO `Signed-off-by` line. They are licensed
  under the repository licenses through the GitHub Terms of Service (#202).
- The PyPI project links and the app's footer and landing links point at
  `/docs/latest` instead of the redirecting `/docs` URL. The docs home drops
  its hero glow and card hover effects to match ciaren.com (#203).
- The test suite builds, signs, installs, and runs every example plugin from
  source (#190).
- Pull-request checks also run against release-preparation branches, and
  routine Dependabot updates for dependencies and GitHub Actions are folded in
  (#137).

### Security

- Patched vulnerable dependencies: aiohttp, anyio, cryptography, gitpython,
  mlflow, pyasn1, and sqlparse in the backend lock file, and `npm audit fix`
  for the frontend and docs (#189).

### Documentation

- Every docs page has a specific search description; README and client links
  point at the live `/docs/latest/` URLs; the docs build now fails on dead
  internal links (#193).
- One start path from installation to the first flow, one sidebar home per
  page, and clearer roles for the plugin tutorial, guide, and reference (#199).
- Source installs need Node.js 20 or newer (vitest 4).
- The README, PyPI description, keywords, and project URLs are clearer, and
  the docs have a social card for link previews (#177).
- The comparison page compares Ciaren with KNIME, Alteryx, and Flowfile by
  name (#204).
- The docs state what plugins can run today: nodes, connectors, and ML model
  types work end to end, while engine, exporter, and validator providers only
  register metadata so far. The ML classification example now imports pandas
  before using it.
- The docs site has a Changelog page with these release notes, checked in and
  kept identical to `CHANGELOG.md` by a test.

## [0.2.0] - 2026-07-20

A repo-wide correctness and hardening pass from an internal audit. Most of it is
straightforward bug fixing, but a few changes alter results or reject input that
previously passed — read **Breaking changes** before upgrading.

### Breaking changes

- **`groupByAggregate` rejects aggregations with no exact polars equivalent**
  (`sem`, `skew`, `kurt`, `size`, `mad`). These previously ran on the pandas
  backend and failed or silently differed elsewhere. *Migration:* switch to a
  supported aggregation, or compute the statistic downstream in a
  `pythonTransform` node.
- **polars `first` / `last` / `nunique` now skip nulls, matching pandas.**
  Groups containing nulls produce different (now correct and engine-consistent)
  values. *Migration:* re-run affected flows; polars results now agree with the
  pandas backend and with the exported code.
- **`concatRows` on polars unions mismatched columns** and null-fills, instead
  of raising. Flows that previously errored now succeed. *Migration:* none.
- **`GET /api/datasets` and `GET /api/flows` return at most 500 rows** by
  default. *Migration:* none for the UI; API consumers that relied on an
  unbounded list should expect truncation until `limit`/`offset` query
  parameters land.
- **A Train node whose model fails to save now fails the run** instead of
  reporting success with an unusable model reference. *Migration:* none — the
  run was already broken downstream; the failure is now visible.
- **Run creation rejects an unknown or cross-project `input_dataset_id`**
  (404 / 400). *Migration:* pass a dataset that exists in the flow's project,
  or omit the field.
- **"Default" is a reserved project name** — creating or renaming a project to
  it returns 400. *Migration:* pick another name.
- **Plugins are re-verified at load.** An installed plugin whose files were
  modified on disk after installation is refused (*migration:* reinstall it to
  re-pin the baseline); an install whose id case-collides with an existing
  plugin is rejected; a plugin whose metadata id differs from its manifest id
  is refused; and a node's declared `provider` is forced to the owning plugin's
  id.
- **Hardened connector mode** (`CIAREN_CONNECTOR_BLOCK_PRIVATE_HOSTS=true`) now
  rejects multi-host / URI-style hostnames (e.g. a comma-separated libpq seed
  list) and refuses `verify_tls: false`. *Migration:* use a single plain
  hostname per connection and keep TLS verification on, or leave the guard off.
- **`pythonTransform` strict mode** (`CIAREN_PYTHON_TRANSFORM_STRICT=true`)
  blocks additional capability modules (`io`, `tempfile`, `socket`, `pickle`,
  …). Imports that are allowed now genuinely work at runtime, where they
  previously failed with an opaque error.

### Security

- Connector SSRF guard now fails closed on multi-host / URI-style hostnames
  (which drivers could expand into a seed list or full URI) and blocks the
  NAT64 range that maps to the cloud metadata endpoint.
- The REST connector re-validates every HTTP redirect hop against the SSRF
  guard, rejects non-`http(s)` redirect targets, refuses to disable TLS
  verification in hardened mode, and no longer forwards `Authorization` /
  API-key headers when a redirect crosses to a different host.
- Marketplace artifact resolution is confined for untrusted (URL-shaped) index
  sources — `file://`, absolute, and `..` paths are rejected — ahead of any
  hosted plugin index.
- Plugins: code integrity is now verified at load (previously only the manifest
  was hashed), a planted or altered bytecode cache can no longer execute in
  place of trusted code, a node's `provider` is bound to its owning plugin, and
  an install whose id case-collides with an existing plugin is rejected.
- SQLite foreign-key enforcement is enabled; the `/api/settings/webhook` auth
  exemption is scoped to `GET`; `pythonTransform` strict mode blocks additional
  capability modules and frame/traceback traversal.
- CI: all GitHub Actions are pinned to commit SHAs (including the OIDC PyPI
  publish jobs), and `API_TOKEN` now documents the need for a long,
  high-entropy value.

### Fixed

- Projects: creating or renaming a project to the reserved name "Default", or
  deleting a project that holds a dataset whose name also exists in the default
  project, no longer returns a 500.
- A `PUT /api/flows` with an explicit `null` project id now moves the flow to
  the default project instead of erroring; an impossible-but-valid cron
  expression (e.g. Feb 30) now returns a validation error instead of a 500.
- Scheduler: daily schedules no longer fire twice during the DST fall-back
  hour; a concurrent user edit is no longer overwritten by a just-finished run;
  a manual "Run now" can no longer start a second concurrent run of a flow the
  scheduler is already running.
- Engine: `groupByAggregate` and `concatRows` now produce identical results on
  the pandas backend, the polars backend, and the exported code (previously a
  config valid on one could fail or differ on another).
- ML: a Train node whose model fails to save now fails clearly instead of
  reporting success with an unusable model; prediction aligns feature columns
  and warns before overwriting an existing column; training hyperparameters are
  bounded to prevent a runaway fit.
- Frontend: file downloads work when an `API_TOKEN` is configured; the flow
  editor warns before discarding unsaved changes; storage-restricted browser
  contexts no longer crash the editor; the "not authorized" message points to
  the real `?api_token=` mechanism.
- Database: networked Postgres/MySQL engines use connection health checks
  (`pool_pre_ping`) so a stale pooled connection no longer surfaces as a 500,
  and startup no longer runs best-effort column patching on Alembic-managed
  databases.
- Listing datasets no longer loads every version of every dataset into memory —
  the latest version and version count come from an aggregate query, so a
  workspace with a long run history stays responsive.

## [0.1.0] - 2026-07-14

First public release of Ciaren — a local-first visual builder for data and ML
workflows that exports clean, readable pandas/polars Python. This is alpha
software: APIs, data models, and generated code may still change before a
stable `1.0`.

### Visual builder

- 80 nodes across 9 categories — inputs, cleaning, columns, reshape,
  analytics, data quality, charts, machine learning, and outputs — including
  8 chart nodes (bar, line, area, scatter, pie, histogram, box plot,
  correlation heatmap) that render instantly from a compact run artifact and
  support one-click PNG export.
- File, SQL, and cloud-storage I/O (S3, GCS, Azure Blob, Snowflake) plus a
  built-in, read-only REST API connector (auth, custom headers, pagination,
  SSRF-guarded).
- Per-node data preview, undo/redo, duplicate flows, and copy/paste nodes
  with their connecting edges.
- Import options with auto-detection — CSV/TSV dialect, encoding, and
  multi-sheet Excel workbooks are detected on upload, with an explicit
  override always available.

### Execution and code export

- Dual-engine execution — **polars** (default) or **pandas**, selectable per
  run.
- Exported Python reads like hand-written code (keyword `assign()`, chainable
  `.loc[lambda _d: …]` filters, fused method chains, reused dataframe
  variables on straight-line flows) and is verified equivalent to the in-app
  run by an automated pandas/polars, eager/lazy equivalence harness.
- Cancel a running run from the UI or API; optional failure webhook
  notifications when a run fails or a schedule auto-disables.

### Data quality and Machine Learning

- Data contract nodes: assert not-null, unique, value range, row count, and
  arbitrary expressions.
- Built-in ML: split, feature engineering, train, predict, and evaluate
  nodes, with MLflow tracking and a Models page. `pip install ciaren` alone
  gives a working ML palette (scikit-learn, MLflow, and joblib are core
  dependencies); XGBoost and LightGBM are available via the `ml` extra.

### Scheduling and automation

- Built-in cron scheduler with retries, catch-up, and auto-disable after
  repeated failures.
- REST, CLI, and webhook-based ways to trigger flows outside the UI.

### Plugin platform

- A versioned, contract-first Plugin API/SDK (`backend/app/plugin_api/`,
  Apache-2.0) — plugins can contribute transformation nodes, ML model types,
  connectors, and schema-driven config forms without forking the core.
- Signed `.ciarenplugin` packaging, local and entry-point discovery, and
  permission-gated model loading.
- `ciaren-client` — a Python SDK for scripting against the server (flows,
  runs, datasets, plugins).
- Two documented example plugins (hello-world node, MLP classifier) covering
  both extension paths.

### Documentation and project

- Full documentation site: getting started, guides, transformation
  reference, recipes, plugin authoring, and API reference.
- Contributing guide, Developer Certificate of Origin (DCO) policy, issue and
  PR templates, and public GitHub Discussions.
- Dual licensing: Ciaren Core is AGPL-3.0-only; the public Plugin API/SDK is
  Apache-2.0 so plugin authors can choose their own license.
- Docker and Docker Compose support for single-container local/self-hosted
  use.

### Security

- pip-audit and npm audit run on every push to `main` and fail CI on new
  high/critical advisories in pinned dependencies.

### Known limitations

- Ciaren is alpha software; recommended for controlled internal workflows
  while the project matures, not yet for critical production jobs.
- Not a distributed or streaming data engine — batch-style local and
  self-hosted workflows are the product center.
- Has not yet completed a formal independent third-party security audit.
