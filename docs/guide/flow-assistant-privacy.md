---
title: "What the flow assistant sends to the provider"
description: "Exactly what Ciaren sends to your model provider for Build, Diagnose and Guides requests, what stays on your server, and how the column-name opt-in works."
search: flow assistant privacy data sent provider what leaves the server column names opt in rows files credentials retention
---

# What the assistant sends to the provider

The assistant calls the model provider you configured with your own API key. This page lists what that call contains.

![What the provider receives (request text, node catalog, canvas types and connections, column types and statistics) and what stays on your Ciaren server (files, rows, names, IDs, labels, scripts, errors and your API key)](/illustrations/guide/assistant-data-boundary.svg)

## Your request text

Every request includes the text you enter, as you entered it. That includes a request that Diagnose fills in for you: **Use** *column* writes the node label and both column names into the request text, so they are sent without the opt-in below. The exception is an unchanged request for one of the node's column settings: your Ciaren server answers it and sends nothing. Keep credentials and confidential row values out of that text. A column name you type in a request is matched to its column, and the model receives that name only as part of your text plus a reference for the column.

## Build

By default the model receives these facts about a Build request:

- the node catalog: node types, categories, port names and a short description;
- the canvas as node types and connections, using temporary references such as `n0` for nodes and `d0` for datasets, but not node labels or the current settings of existing nodes;
- for each dataset column it asks about, a reference and a coarse type, plus the dataset's row count and each column's null fraction, distinct count and whether the column is unique, taken from the stored profile;
- the column types and references that the placeholder-row checks report for each node, with no counts or flags such as whether a result is empty.

Other column names reach the provider only when you opt in for a single request with **Include column names in this request**. The option also sends the names of derived columns in the check results.

Special cases:

- A Join repair sends the question, a temporary Join reference, its current mode and, during diagnosis, the failure category and kind.
- The shipping regression sends temporary join, target and predictor references.
- Documentation questions (Guides) send up to five bundled passages without canvas context.

## Diagnose

Diagnose sends the question, the canvas facts above and these facts about the failure:

- a category (`schema`, `input` or `configuration`) and a fixed kind such as `missing_column`;
- the failing node's position on the canvas and its node type, or `plugin` for a node type outside the built-in catalog;
- for a missing column on a single-input cleaning flow, the position of the suggested column in the column list that flow's planner already receives.

With **Include column names in this request**, it also sends the missing column's name. The error message, the run's columns and the node label are not added to the request.

## What always stays on the server

Files, samples, row values, filenames, dataset IDs, connection details, node labels, scripts, full configuration, raw logs and error traces stay on the server unless they appear in your request text. Replies shown in the panel use the names you see in the editor, never internal references. Recommendations and citations are rendered as text.

The assistant cannot run a pipeline. Review uses ordinary Ciaren nodes, so the existing run, export and undo controls continue to work.

## What the provider does with it

Retention, logging and training policies belong to your provider and account. Ciaren sends OpenAI requests with storage disabled. For other providers, check the terms for the plan you use, especially unpaid or free tiers. See [Providers, models and API keys](flow-assistant-providers.md).
