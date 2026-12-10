---
title: Configuration Reference
description: "Every CIAREN_ environment variable with its default: server, security, scheduler, machine learning, plugins and the flow assistant."
search: configuration reference env variables CIAREN settings defaults environment dotenv
---

# Configuration Reference

Every setting is an environment variable with the `CIAREN_` prefix. You can set
it in the shell, in a `.env` file in the directory you start Ciaren from, or (for
a few) as a `ciaren serve` flag. [Advanced Setup](/guide/advanced-setup) explains
which source wins.

- Booleans are `true` or `false`. Lists, such as `CIAREN_CORS_ORIGINS`, are JSON.
- **UI** marks the settings you can also edit on the
  [Settings page](/guide/advanced-setup#the-settings-page). A saved override
  there takes precedence over the variable until you reset it.
- `ciaren info` prints the resolved values (secrets are shown only as set or
  unset). `ciaren check` validates them.

## Server and storage

| Variable | Default | Description |
| --- | --- | --- |
| `CIAREN_ENVIRONMENT` | `development` | Environment label. `production` makes `ciaren db reset` refuse without `--force` |
| `CIAREN_DEBUG` | `false` | Extra debug behavior |
| `CIAREN_LOG_FORMAT` | `auto` | `auto` (color on a terminal, else plain), `text`, or `json` |
| `CIAREN_DATABASE_URL` | `sqlite+aiosqlite:///./ciaren.db` | Async database URL. See [Database and data directory](/guide/database-setup) |
| `CIAREN_DATA_DIR` | `.data` | Directory for uploads, run outputs, and previews |
| `CIAREN_FRONTEND_DIST` | None | Path to a built frontend that the backend serves. By default Ciaren serves the copy bundled in the wheel, or `frontend/dist` in a source checkout |
| `CIAREN_DEFAULT_ENGINE` | `polars` | Dataframe engine for runs that do not pick one: `polars` or `pandas`. **UI** |
| `CIAREN_EXECUTION_MODE` | `thread` | How compute is offloaded: `thread` or `process`. See [Execution tuning](/guide/execution-tuning). **UI** |
| `CIAREN_RUN_TIMEOUT_SECONDS` | `0` | Abandon a run after this many seconds (`0` means no limit). **UI** |
| `CIAREN_MAX_UPLOAD_SIZE_MB` | `100` | Maximum API request body and uploaded file size in MiB. Multipart bodies get an extra 64 KiB for form fields and framing. **UI** |
| `CIAREN_DATASET_RETENTION_DAYS` | `30` | Days to keep the files of a soft-deleted dataset before they are purged. **UI** |
| `CIAREN_SEED_DEMO` | `true` | Seed the Demo project on first start |
| `CIAREN_SEED_RUN_FLOWS` | `false` | Run the newly seeded demo flows once |

## Security

| Variable | Default | Description |
| --- | --- | --- |
| `CIAREN_API_TOKEN` | None | Bearer token required for `/api/*` requests. Send it as `Authorization: Bearer <token>` or `X-Ciaren-Token` |
| `CIAREN_WEBHOOK_SECRET` | None | Enables `POST /api/flows/{id}/trigger`, authenticated with `X-Ciaren-Secret`. See [Webhook Trigger](/guide/webhook) |
| `CIAREN_CORS_ORIGINS` | `["http://localhost:5173"]` | Allowed CORS origins. The CSRF origin guard also trusts them |
| `CIAREN_TRUSTED_HOSTS` | `[]` | Extra exact hostnames for the API `Host` and browser `Origin` checks when no API token is configured. See [production deployment](/guide/production-deployment#reverse-proxy-and-origins) |
| `CIAREN_PYTHON_TRANSFORM_STRICT` | `false` | Stricter static checks for Python Transform scripts |
| `CIAREN_CONNECTOR_BLOCK_PRIVATE_HOSTS` | `false` | Refuse connector endpoints that resolve to private or internal addresses |
| `CIAREN_STORAGE_ALLOWED_ROOTS` | `[]` | Confine Local Storage roots and SQLite or DuckDB files to these directories. Empty (the default) allows any folder |
| `CIAREN_SECRET_ENV_ALLOWLIST` | `[]` | Environment variables (or `PREFIX*` patterns) that an `env:` secret reference may name. Empty (the default) allows any variable except Ciaren's own `CIAREN_*` variables, which are always refused |
| `CIAREN_SECRET_FILE_DIRS` | `[]` | Folders that `file:` secret references may read. Defaults to `<DATA_DIR>/secrets` and `/run/secrets`, and is always enforced |

See the [security model](/security/local-first-trust-model) for what each guard
protects.

## Scheduler and notifications

| Variable | Default | Description |
| --- | --- | --- |
| `CIAREN_SCHEDULER_ENABLED` | `true` | Run the background scheduler |
| `CIAREN_SCHEDULER_POLL_INTERVAL_SECONDS` | `30` | How often the scheduler looks for due schedules. **UI** |
| `CIAREN_SCHEDULER_MAX_CONCURRENT_RUNS` | `1` | Maximum simultaneous scheduled runs. **UI** |
| `CIAREN_SCHEDULER_MAX_CONSECUTIVE_FAILURES` | `5` | Failed runs before a schedule disables itself (`0` means never). **UI** |
| `CIAREN_NOTIFY_WEBHOOK_URL` | unset | POST a JSON alert here when a run fails or a schedule auto-disables. See [Webhook Trigger](/guide/webhook#failure-notifications) |
| `CIAREN_NOTIFY_WEBHOOK_SECRET` | unset | Sent as `X-Ciaren-Secret` so the receiver can verify the sender |

## Machine learning

| Variable | Default | Description |
| --- | --- | --- |
| `CIAREN_ML_ENABLED` | `true` | Enable the ML routes and nodes. Set `false` to disable them |
| `CIAREN_MLFLOW_TRACKING_URI` | `./mlruns` | MLflow tracking URI. The Docker image sets `/data/mlruns` |
| `CIAREN_MLFLOW_REGISTRY_URI` | None | MLflow registry URI. Defaults to the tracking URI |
| `CIAREN_ML_ARTIFACT_DIR` | `ml_artifacts` | Local model artifact folder, under `DATA_DIR` when relative |
| `CIAREN_ML_MAX_MODEL_SIZE_MB` | `500` | Largest model artifact the guardrails accept. **UI** |
| `CIAREN_ML_MAX_TRAINING_ROWS` | `5000000` | Most rows accepted for one training job. **UI** |
| `CIAREN_ML_MAX_FEATURE_COLUMNS` | `500` | Most feature columns accepted for one training job. **UI** |
| `CIAREN_ML_MAX_HYPERPARAMETER_VALUE` | `100000` | Largest value for compute-scaling hyperparameters such as `n_estimators` or `max_iter` |

## Plugins and marketplace

| Variable | Default | Description |
| --- | --- | --- |
| `CIAREN_PLUGINS_DIR` | None | Extra plugin folders to scan (`os.pathsep`-separated), in addition to `~/.ciaren/plugins`. See [Writing a plugin](/plugins/writing-a-plugin) |
| `CIAREN_REQUIRE_TRUSTED_PLUGINS` | `false` | Require trusted signatures for API uploads and marketplace installs; clients cannot disable this policy |
| `CIAREN_PLUGIN_PERMISSION_ENFORCEMENT` | `off` | `off`, `warn` (log ungranted actions), or `enforce` (block them). Not a sandbox: see [Plugin Security](/security/plugin-security#opt-in-runtime-enforcement) |
| `CIAREN_MARKETPLACE_INDEX` | bundled catalog | Path to a local marketplace index JSON for Explore. `none` disables it |
| `CIAREN_MARKETPLACE_LICENSE_ISSUER_KEYS` | unset | Registers a `TokenLicenseProvider` per issuer key, to validate plugin license tokens at startup |

## Flow assistant

`<PROVIDER>` is one of `OPENAI`, `ANTHROPIC`, `DEEPSEEK`, `OPENCODE`, `GEMINI`,
or `BEDROCK`. [Run the flow assistant on a server](/guide/flow-assistant-server)
explains key sources and limits, and [providers and models](/guide/flow-assistant-providers)
lists the models.

| Variable | Default | Description |
| --- | --- | --- |
| `CIAREN_ASSISTANT_ENABLED` | `true` | Set `false` and restart to turn the [assistant](/guide/flow-assistant) off on the server |
| `CIAREN_ASSISTANT_PROVIDER` | `off` | Server-managed provider: `openai`, `anthropic`, `deepseek`, `opencode`, `gemini`, `bedrock`, or `off`. A key selected on **Connections → Assistant API keys** takes precedence |
| `CIAREN_ASSISTANT_<PROVIDER>_MODEL` | provider default | Model for that provider. See [providers and models](/guide/flow-assistant-providers#providers-and-listed-models) |
| `CIAREN_ASSISTANT_<PROVIDER>_EFFORT` | `default` | Reasoning effort. OpenAI, Anthropic, DeepSeek, and Gemini have one |
| `CIAREN_ASSISTANT_<PROVIDER>_KEY_SOURCE` | `env` | Where the server reads the key: `env` (`CIAREN_ASSISTANT_<PROVIDER>_API_KEY`) or `file` (a file in `CIAREN_ASSISTANT_SECRET_DIR`) |
| `CIAREN_ASSISTANT_SECRET_DIR` | `/run/ciaren-assistant-secrets` | Folder of read-only key files named after the provider |
| `CIAREN_ASSISTANT_TURNS_PER_HOUR` | `60` | Provider calls per rolling hour and process |
| `CIAREN_ASSISTANT_TOKENS_PER_HOUR` | unset | Optional cap on provider input and output tokens per rolling hour |

Keys saved on the **Connections** page live in the OS keychain, not in these
variables.
