---
title: Connector Plugins
description: "Build Ciaren connector plugins for REST APIs, databases, and object storage: test, list, read, and write, with a connection form built from metadata."
search: plugin connector connectorruntime connectorspec rest api database storage sql input dynamic form config_schema
---

# Connector Plugins

A connector plugin adds a **data source or sink Ciaren doesn't support in
core**: an internal REST API, a niche database, a proprietary warehouse, an
object store. Once installed and approved:

- it appears as a card on the **Connections** page (in a *From plugins*
  section, with a Plugin badge);
- its connection form is **driven by your metadata**: the standard flags
  (host/port, auth) plus any fields you declare in `config_schema`;
- connections can be **tested**, and their tables/objects **listed**;
- flows read it through the standard **SQL Input** node (sql-ish kinds) or
  **Storage Input** node (storage kind), and write through the matching output
  nodes. Ciaren materializes frames to parquet snapshots exactly as it does
  for built-in databases.

This is the intended path for most new integrations. The open core keeps a small
set of broadly useful connectors; product-specific, internal, or long-tail
systems should be packaged as plugins instead of proposed as built-in core
connectors.

::: tip Generic HTTP APIs are already covered in core
Ciaren ships a built-in [REST API connector](/guide/rest-api-connections) with
auth, headers, pagination, and parsing options, so you don't need a plugin to
read a JSON/CSV API. Build a connector plugin when you need something the
generic connector can't express: a proprietary wire protocol, a niche database
driver, a SaaS product's specific API shape, or write support.
:::

The code below sketches a minimal connector for an internal service; the
[core REST API connector's source](https://github.com/ciaren-labs/Ciaren/blob/main/backend/app/connectors/rest_api.py)
is a fuller reference for request handling, auth, and pagination patterns.

![Add-connection dialog: plugin-contributed connectors appear in their own "From plugins" section with a Plugin badge](/screenshots/connection-add-dialog-plugins.png)

![A plugin connector's connection form: standard auth fields plus fields rendered from the connector's config_schema](/screenshots/connection-form-plugin-connector.png)

## The two halves: spec + runtime

A connector is a `ConnectorSpec` (catalog + form metadata) plus a
`ConnectorRuntime` (behavior), both registered by a `ConnectorProvider`:

```python
from app.plugin_api import (
    ConnectorProvider, ConnectorRuntime, ConnectorSpec, ConnectorTestResult, Permission,
)

class InventoryRuntime(ConnectorRuntime):
    def test(self, config) -> ConnectorTestResult:
        ...  # cheap reachability/auth check

    def list_tables(self, config) -> list[dict]:
        return [{"name": t, "schema": None, "row_count": None} for t in ("stock", "warehouses")]

    def read(self, config, options):     # REQUIRED: returns a pandas DataFrame
        table = options.get("table") or options.get("path")
        ...

class InventoryConnectorProvider(ConnectorProvider):
    def connectors(self):
        return [
            ConnectorSpec(
                id="acme-inventory",
                label="Acme Inventory",
                kind="sql",                       # sql-ish → readable via SQL Input
                provider="acme.inventory-connector",
                permissions=(Permission.network, Permission.credentials),
                metadata={"needs_host": True, "needs_auth": True, "supports_query": False},
                config_schema={"fields": [
                    {"key": "site_id", "label": "Site", "type": "string", "required": True},
                    {"key": "include_archived", "type": "boolean", "default": False},
                ]},
            )
        ]

    def connector_implementations(self):
        return {"acme-inventory": InventoryRuntime()}
```

### What `config` and `options` contain

The runtime never touches the database row or the ORM. Ciaren flattens the
saved connection into a plain mapping per call:

```python
config = {
  "host": …, "port": …, "database": …, "username": …,
  "password": …,   # resolved from the connection's secret reference for this ONE call
  "options": {...} # your config_schema fields land here
}
```

`options` on `read`/`write` carries the flow node's config (`mode`/`table`/
`schema`/`query` from a SQL node, `path`/`format` from a storage node), plus
`limit` for bounded preview reads (apply it if your source can, Ciaren enforces
it afterwards regardless).

### Choosing a `kind`

| `kind` | Listed under | Readable via | Writable via |
| --- | --- | --- | --- |
| `"sql"`, `"api"`, anything not below | Databases (SQL nodes) | **SQL Input** (`list_tables` + `read`) | **SQL Output** (`write`) |
| `"storage"` | Storage nodes | **Storage Input** (`list_objects` + `read`) | **Storage Output** (`write`) |
| `"mlflow"` | Experiment tracking | n/a | n/a |

Only `read` is required. Optional methods you don't implement surface in the
UI/API as a clear *"not supported by this connector"* message, never a 500.

::: tip Flow assistant
The [flow assistant](/guide/flow-assistant) never adds or configures SQL or Storage
nodes, connections or credentials, so it cannot use a plugin connector. Wire these
nodes in the editor.
:::

## Secrets

Ciaren never stores a connection password, and plugin connectors inherit that.
The connection stores a **secret reference** (an env var name, `keyring:NAME` for
the OS keychain, or `file:/path`). Ciaren resolves it and passes the value into
your runtime's `config["password"]` for one call. Never persist it.

If you need more than one secret, take env-var *names* as `config_schema` fields
(mark them `"secret": true` so they render masked), resolve them with
`os.environ` yourself, and document that clearly. For `api`-kind connectors,
Ciaren also refuses to save plaintext credentials in options such as `headers`
or `query_params`, the same as the built-in REST API connector.

## Security model

- Your runtime only becomes reachable after the user **approved** the plugin
  and granted its manifest permissions (`network`, `credentials`,
  `database_access`, …); gated plugins are never even imported.
- When `CIAREN_CONNECTOR_BLOCK_PRIVATE_HOSTS=true` (off by default), the host
  runs its **SSRF guard** before invoking your runtime, on the connection's
  `host` and on any option that looks like a URL or host (`base_url`,
  `endpoint`, and similar). It is the same guard the core connectors use.
- Failures in your runtime surface as clean connection-test failures or 400s;
  a broken plugin can't crash the connections API.

Remember the honest boundary: permissions are a **disclosure and gating
mechanism**, not a sandbox: approved plugin code runs with the server's
access. See [Plugin Security & Permissions](/security/plugin-security).

## When to open an issue

Open a core issue when:

- an existing built-in connector or plugin API behavior is broken;
- the Plugin SDK is missing a capability needed to implement a connector safely;
- the docs are unclear or an example is wrong.

For "please support service X" requests, start in GitHub Discussions and treat
the work as a community plugin unless maintainers explicitly accept it into
core.

## Try it

Install a connector plugin from the Plugins page (or drop one into
`CIAREN_PLUGINS_DIR`) and approve it. On the **Connections** page its card
appears under *From plugins*; fill the form it declares, test, and save. In a
flow, add **SQL Input** (or **Storage Input** for storage kinds), choose the
connection, and pick a table/endpoint. For plain HTTP APIs, reach for the
built-in [REST API connector](/guide/rest-api-connections) first.

## See also

- [ML Model Plugins](/plugins/ml-model-plugins): the other big executable extension point
- [Plugin API Reference](/plugins/api-reference): `ConnectorRuntime`, `ConnectorSpec`, `ConfigFieldSpec`
- [Connections guide](/guide/connections): connections from a user's perspective
- [Packaging & Distribution](/plugins/packaging-and-distribution): ship it signed
