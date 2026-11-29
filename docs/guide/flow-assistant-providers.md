---
title: "Flow assistant providers, models and API keys"
description: "Add an OpenAI, Anthropic, DeepSeek, OpenCode, Google Gemini or AWS Bedrock API key to Ciaren, choose a model and reasoning effort, and manage saved keys."
search: flow assistant providers models api keys connections keychain openai anthropic claude deepseek opencode gemini bedrock effort reasoning
---

# Providers, models and API keys

The assistant is bring-your-own-key and starts off. Add a provider API key under **Connections → Assistant API keys** to turn it on. A ChatGPT or Claude chat subscription does not supply an API key: the API has separate billing.

On a server without an OS keychain, such as a container, an administrator sets the key instead. See [Run the assistant on a server](flow-assistant-server.md).

## Add a key

1. Open **Connections** and choose **Add API key** under **Assistant API keys**.
2. Name the key and pick the provider.
3. Pick a model from the list, or choose **Other model…** and type the provider's exact model ID. Typed models are not tested with Ciaren. They use tool calling, so a model without it fails with a provider error.
4. Set a reasoning effort when the provider offers one.
5. Read the storage notice and confirm it, then save.

![Connections page with the Assistant API keys section above the data connections. One OpenAI key is in use and enabled.](/screenshots/assistant-keys.png)

Ciaren saves the key in the OS keychain of the computer that runs it: Windows Credential Manager, macOS Keychain or Secret Service. Keep the keychain unlocked. **Add API key** stays disabled, with a note, on a computer where Ciaren finds no supported keychain, such as a headless server or container.

The database stores only the name, provider, model, effort and state. Ciaren never shows a saved key again. Entries use a separate service derived from the resolved data directory.

## Manage saved keys

- The assistant uses one key at a time. The first key you add becomes the one in use. To switch, select another enabled key.
- Clear **Enabled** to stop using a key without removing it. A disabled key cannot be selected, and disabling the key in use leaves none selected until you pick one.
- Use the pencil button to rename a key, change its model or effort, or replace the key. A replacement asks for the storage notice again. The provider of a saved key is fixed.
- **Remove** deletes the key from the keychain.

Anyone who can use this Ciaren server can run the assistant with the key in use, on your bill. Prefer a key with a spending limit.

## Providers and listed models

| Provider | Listed models | Effort in Ciaren | API family | Build mode |
| --- | --- | --- | --- | --- |
| OpenAI | `gpt-6.2-sol`, `gpt-6-luna`, `gpt-6.1-terra`, `gpt-6.2-astra` | default, low, medium, high | Responses with storage disabled | Tool calling |
| Anthropic | `claude-sonnet-5-5`, `claude-haiku-5-5`, `claude-opus-5-5`, `claude-fable-5-2` | default, low, medium, high | Messages, adaptive thinking for explicit efforts | Tool calling |
| DeepSeek | `deepseek-flash`, `deepseek-v4-pro` | default, none, low, high, max | Chat Completions | Tool calling |
| OpenCode Console | `minimax-m3`, `glm-5.3-flash`, `kimi-k3.1-pro` | provider default | Paid OpenAI-compatible Chat Completions | Guided plans only |
| Google Gemini | `gemini-4-hydrogen`, `gemini-3.5-flash-lite`, `gemini-4-neon`, `gemini-4-argon` | default, low, medium, high | Gemini Developer API GenerateContent | Tool calling |
| AWS Bedrock (US) | `us.amazon.nova-2-lite-v1:0`, `us.anthropic.claude-sonnet-5-5`, `us.openai.gpt-6-luna` | provider default | Converse from `us-east-1` | Tool calling |

The new-key picker starts with GPT-6.2 Sol or Claude Sonnet 5.5 for their respective providers. GPT-6 Luna and Claude Haiku 5.5 are lower-cost options. Claude Mythos is not prelisted because access is restricted. Availability depends on your account, and Claude Fable 5.2 has additional data-retention requirements.

"Default" follows the model's normal reasoning setting. For a direct DeepSeek API key, choose **DeepSeek** and `deepseek-flash`. An OpenCode Go credential belongs to OpenCode, and this version's OpenCode adapter has no DeepSeek model.

Existing keys and environment configurations keep working with `gpt-5-mini`, `gpt-5`, `claude-sonnet-4-6`, `minimax-m2.7` and `kimi-k2.6` as long as the provider still serves them. These IDs are no longer suggested for new keys.

Each provider has its own fixed HTTPS destination, model and credential. Model choice never overrides the provider's host, and typed Gemini and Bedrock models use a plain ID (not a URL, resource path or ARN). OpenCode's Console API routes vary by family and its free-tier chat models are restricted to OpenCode clients, so use an OpenCode Console API key for this adapter. Model availability, provider retention and charges depend on the provider and account.

Provider references: [OpenAI reasoning](https://developers.openai.com/api/docs/guides/reasoning), [Anthropic thinking](https://platform.claude.com/docs/en/build-with-claude/extended-thinking), [DeepSeek thinking](https://api-docs.deepseek.com/guides/thinking_mode/) and [OpenCode Console inference](https://opencode.ai/docs/console/api/inference).

## Google Gemini

1. Create a [Gemini API key in Google AI Studio](https://aistudio.google.com/api-keys).
2. Select **Google Gemini** and start with `gemini-4-hydrogen`, or `gemini-3.5-flash-lite` for lower-cost tests.

This integration uses the Gemini Developer API, not Vertex AI or service-account credentials. Check [Google's API terms](https://ai.google.dev/gemini-api/terms) before using real workflows, especially with unpaid quota. For server configuration, see [Run the assistant on a server](flow-assistant-server.md#google-gemini-and-aws-bedrock-variables).

## AWS Bedrock (US)

1. Create an [Amazon Bedrock API key](https://docs.aws.amazon.com/bedrock/latest/userguide/api-keys.html).
2. Select **AWS Bedrock (US)** and start with `us.amazon.nova-2-lite-v1:0`.

Ciaren accepts the Bedrock bearer key, not an IAM access-key pair, and does not refresh expired keys. Allow model invocation from N. Virginia (`us-east-1`) and in the US destinations permitted by your chosen [inference profile](https://docs.aws.amazon.com/bedrock/latest/userguide/cross-region-inference.html). This adapter does not support region selection, IAM-role authentication or ARN-based profiles. Review your AWS model access, invocation logging and processing-region requirements before enabling it.
