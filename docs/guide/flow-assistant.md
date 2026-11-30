---
title: "AI flow assistant for visual ETL"
description: "Build a Ciaren flow from a plain-language prompt with your own OpenAI, Claude, Gemini, Bedrock, DeepSeek or OpenCode API key, review the proposed nodes, and see limits and privacy."
search: flow assistant AI natural language build flow BYOK API key privacy limits diagnose guides activity history revert openai anthropic deepseek prompt no-code
---

# Flow assistant for visual ETL

The Ciaren flow assistant builds a data flow from a plain-language request. Describe the flow you want, and the assistant proposes nodes, settings and connections for the canvas, checks the result and shows it to you for review. You can keep editing the flow by hand at any point.

- Nothing is saved until you choose **Apply and save**.
- Nothing runs until you choose **Run**.
- The assistant is bring-your-own-key and starts off. Add a provider API key under **Connections → Assistant API keys** to turn it on.

Review every proposal. The assistant's own checks confirm types and wiring, not that your data produces the result you want.

![The assistant loop: you ask, the assistant drafts and checks on placeholder rows, you review and apply, a revision is saved that you can reverse. Running is a separate step.](/illustrations/guide/assistant-review-loop.svg)

## Start here

Follow [Set up the AI assistant and build a CSV flow](flow-assistant-quick-start.md) for a first run, then try the 20 tested prompts in [Prompt examples](flow-assistant-examples.md).

## In this section

| Page | Read it to |
| --- | --- |
| [Build, review and apply](flow-assistant-build.md) | Ask for a flow, read a proposal, answer its questions, cancel or undo |
| [What the assistant can build](flow-assistant-capabilities.md) | See the node list, what it refuses, how it checks a draft and the per-request limits |
| [Walkthroughs](flow-assistant-walkthroughs.md) | Repair a Join that drops an order, or train a shipping cost model from three CSVs |
| [Guides, Diagnose and canvas tools](flow-assistant-diagnose.md) | Ask about Ciaren, explain a failed run, check the canvas |
| [Activity and reversal](flow-assistant-activity.md) | Review saved assistant changes and reverse one |
| [What the assistant sends to the provider](flow-assistant-privacy.md) | See exactly what leaves your server |
| [Providers, models and API keys](flow-assistant-providers.md) | Add a key, choose a model and effort |
| [Run the assistant on a server](flow-assistant-server.md) | Configure keys with environment variables or secret files, set hourly limits |

To give an external agent a read-only catalog tool, see [Connect your own agent](external-agent.md).

## What leaves the server

The provider receives your request text, the node catalog, the canvas as node types and connections with temporary references, and column types and profile statistics. Files, rows, filenames, dataset IDs, connection details, node labels, scripts and error traces stay on the server unless they appear in your request text. Other column names are sent only when you opt in for one request. See [What the assistant sends to the provider](flow-assistant-privacy.md) for the full list.

## Deployment and credentials

Keys are saved in the OS keychain of the computer that runs Ciaren, or configured by an operator through environment variables or a mounted secret file. Anyone who can use the server can run the assistant with the key in use, on your bill, so prefer a key with a spending limit. Setup steps are in [Providers, models and API keys](flow-assistant-providers.md), and operator settings are in [Run the assistant on a server](flow-assistant-server.md).

### Server-managed keys

Set `CIAREN_ASSISTANT_PROVIDER` and the per-provider variables described in [Run the assistant on a server](flow-assistant-server.md#server-managed-keys). `CIAREN_ASSISTANT_ENABLED=false` turns the assistant off.

## Provider contracts

OpenAI, Anthropic, DeepSeek, OpenCode Console, Google Gemini and AWS Bedrock (US) are supported. The listed models, reasoning efforts and API families are in the table at [Providers, models and API keys](flow-assistant-providers.md#providers-and-listed-models).
