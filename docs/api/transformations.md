---
title: Transformations API
description: "Transformations REST API reference for Ciaren: list the registered transformation node types and preview a single transformation against sample data."
search: api transformations list preview node types sample
---

# Transformations API

| Method | Path | Description |
| --- | --- | --- |
| `GET` | `/api/transformations` | List available transformation types |
| `POST` | `/api/transformations/preview` | Preview a single transformation against sample data |

`GET /api/transformations` returns the registered transformation type names
(66 in this release, ML ones only when ML is enabled; `?category=etl` or
`?category=ml` narrows the list) from
[`app/engine/registry.py`](https://github.com/ciaren-labs/Ciaren/blob/main/backend/app/engine/registry.py).
`POST /api/transformations/preview` runs one node's config on a sample of a
dataset (`{"type", "dataset_id", "config"}`) — this powers the editor's live preview without saving a run.

:::tip Full node metadata
`GET /api/transformations` returns only type names. For the complete node catalog
(labels, categories, handles, default config — including plugin-contributed
nodes), use [`GET /api/catalog/nodes`](./catalog.md).
:::

## See also

- [Catalog & Plugins API](./catalog.md) — full node metadata + plugin introspection
- [Transformations Reference](/transformations/overview) — every node and its config
- [Flows API](./flows.md)
