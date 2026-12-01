# ciaren-client

`ciaren-client` is the lightweight Python SDK for Ciaren. It talks to the
Ciaren REST API without installing the full application.

> The latest release in this checkout is `0.5.0`. For the unreleased additions below, install from this repository.

## Install

```bash
python -m pip install ciaren-client
```

For local development from this repository:

```bash
pip install -e path/to/Ciaren/client
```

## Quick Start

```python
from ciaren_client import Ciaren

with Ciaren("http://localhost:8055") as client:
    flow = client.get_flow("flow-id")
    run = client.create_run(flow["id"], expected_revision=flow["updated_at"])
    print(run["status"])
```

Async usage is available through `AsyncCiaren`:

```python
from ciaren_client import AsyncCiaren

async with AsyncCiaren("http://localhost:8055") as client:
    page = await client.list_flow_activity("flow-id")
    for change in page["entries"]:
        print(change["date"], change["details"])
```

## What It Covers

The client includes typed sync and async methods for projects, datasets, flows,
runs, schedules, connections (including OS-keychain secrets), catalog metadata,
transformations, runtime app settings, ML helpers, plugins, marketplace
endpoints, webhook triggers, and SSE run logs.

Use `upload_dataset` to select a CSV dialect or an Excel sheet, and
`import_flow_document` to load a portable flow. Pass a stable
`idempotency_key` to `trigger` when your delivery system retries webhooks.

Use `api_token` when the server is configured with `CIAREN_API_TOKEN`.
Use `webhook_secret` only for `trigger()`, which calls the webhook endpoint.

License: Apache-2.0.

See the [SDK documentation](https://ciaren.com/docs/latest/guide/sdk).
