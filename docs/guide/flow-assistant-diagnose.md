---
title: "Guides, Diagnose and canvas tools in the flow assistant"
description: "Ask the Ciaren assistant about the docs, diagnose a failed run from its stored results, and use the Check canvas and Explain selected node tools without a provider."
search: flow assistant diagnose failed run guides docs question check canvas explain selected node missing column fix error
---

# Guides, Diagnose and canvas tools

Besides Build, the assistant panel has two other tasks and two local tools. See [Build, review and apply](flow-assistant-build.md) for the panel basics.

## Guides

Ask a question about the editor, exports, parameters, scheduling or another bundled guide. The server searches the local English-language index and sends up to five matching passages to the selected model, which picks one. The answer is that passage, with a link to its exact Git revision and line. An unsupported question can return no matching passage.

## Diagnose

Diagnose looks at this flow's most recent failed run. With no failed run, it says so.

The server reads the run's stored node results and error locally and shows a diagnosis card with three parts:

- the node that failed, with a link to its inspector;
- what happened;
- the next step.

### Missing columns

For a column that is missing from the node's input, the card names the column, lists the columns the input had in that run and suggests the closest name.

- When a step before it removed or renamed the column, the card names that step.
- When the dataset version the run read lacked the column and another version has it, the card suggests **Update to latest** or pinning that version.
- **Use** *column* fills in a Build request that changes only that node's column. Nothing is sent until you submit it. When the column is one of the node's column settings and you submit the request unchanged, your Ciaren server answers it without a model call, and the proposal changes only that setting. Otherwise, for example when the column appears in an expression or you edit the text, the request goes to the model like any other Build request, with the node label and both column names in it.
- Names are shown without invisible formatting characters and are cut at 96 characters. When that changes a name, no fix button is offered.

### Other failure kinds

Each of these has a fixed next step: type and cast errors, unparsed dates, join keys of different types, division by zero or missing values, empty input, an unavailable dataset or version, connection, credential and permission failures, time limits and interrupted runs, Python transform errors and missing settings.

### Proposed fixes

Diagnose can propose a fix in two cases: an inner Join that drops unmatched left rows, on a canvas made only of Join-related nodes, and a single-input flow of basic cleaning steps.

On any other canvas, the model picks one of four fixed checks to add as advice. The reply shows the diagnosis, the advice and, without a column fix, a note that it needs a manual edit.

A proposed fix goes through the same review and save path as Build. An old failure may no longer match the current canvas, so check it before applying.

What Diagnose sends to the provider is listed in [What the assistant sends to the provider](flow-assistant-privacy.md#diagnose).

## Canvas tools
## Canvas tools

- **Check canvas** applies the editor's validation rules and links node-specific issues to their inspector.
- **Explain selected node** shows the node's summary, a usage tip, and a link to the **Ciaren node guide**.

Both run locally on your device (marked **On device** in the panel) without a provider and appear on the **Conversation** tab, including when no API key is configured.

### Try both tools without an API key

1. **Check a canvas issue:** Open a flow and add a **Join / Merge** node from the palette without connecting its inputs. Choose **Assistant → Conversation → Check canvas**. The panel lists the validation messages—such as `Join / Merge: the "left" input is not connected.` and `Join / Merge: Provide a join key (or both left & right keys)`—with an **Inspect node** link under each item. Choose **Inspect node** to select that step on the canvas and open its settings.
2. **Explain a selected node:** With **Join / Merge** (or another built-in node) selected on the canvas, choose **Explain selected node**. The panel shows a short summary (*"Combines two tables side-by-side on matching key columns — equivalent to SQL JOIN."*), a tip (*"Connect the two sources to the 'left' and 'right' handles on the node."*), and a **Ciaren node guide** link.

A clean **Check canvas** result only verifies static editor rules (such as wired inputs and required fields); it does not guarantee a successful run once real data is loaded.