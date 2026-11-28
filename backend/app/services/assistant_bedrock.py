# SPDX-License-Identifier: AGPL-3.0-only
"""Translate the assistant's bounded transcript to Amazon Bedrock Converse."""

from __future__ import annotations

import re
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from app.services.assistant_provider import Message, Step, Tool

_TOOL_USE_ID = re.compile(r"[a-zA-Z0-9_.:-]{1,64}")


class BedrockConverse:
    """Model selection belongs in the URL; the wire format is model-independent."""

    def build(
        self, model: str, effort: str, system: str, messages: list[Message], tools: list[Tool] | None, max_output: int
    ) -> dict[str, Any]:
        wire: list[dict[str, Any]] = []
        for message in messages:
            role = message["role"]
            if role == "assistant":
                # Echo the original blocks, including reasoning signatures and redacted bytes.
                wire.append({"role": "assistant", "content": message["echo"]})
            elif role == "tool":
                result = {
                    "toolResult": {
                        "toolUseId": message["call_id"],
                        "content": [{"text": message["content"]}],
                    }
                }
                # Converse expects all results from one assistant turn in one user message.
                if wire and wire[-1]["role"] == "user" and "toolResult" in wire[-1]["content"][0]:
                    wire[-1]["content"].append(result)
                else:
                    wire.append({"role": "user", "content": [result]})
            else:
                wire.append({"role": "user", "content": [{"text": message["content"]}]})

        body: dict[str, Any] = {
            "system": [{"text": system}],
            "messages": wire,
            "inferenceConfig": {"maxTokens": max_output},
        }
        if tools:
            body["toolConfig"] = {
                "tools": [
                    {
                        "toolSpec": {
                            "name": tool["name"],
                            "description": tool["description"],
                            "inputSchema": {"json": tool["parameters"]},
                        }
                    }
                    for tool in tools
                ],
            }
        return body

    def parse(self, envelope: dict[str, Any]) -> Step:
        # The caller imports this codec to populate its registry.
        from app.services.assistant_provider import Step, ToolCall, _tokens_of

        stop = envelope.get("stopReason")
        if stop not in ("end_turn", "tool_use"):
            raise ValueError("Incomplete completion")
        message = envelope["output"]["message"]
        if not isinstance(message, dict) or message.get("role") != "assistant":
            raise ValueError("Invalid Converse message")
        content = message.get("content")
        if not isinstance(content, list) or not content:
            raise ValueError("Invalid Converse content")
        calls: list[ToolCall] = []
        text: list[str] = []
        ids: set[str] = set()
        for block in content:
            if not isinstance(block, dict) or len(block) != 1:
                raise ValueError("Invalid Converse content block")
            if "toolUse" in block:
                use = block["toolUse"]
                if not isinstance(use, dict):
                    raise ValueError("Invalid Converse tool call")
                call_id, name, args = use.get("toolUseId"), use.get("name"), use.get("input")
                if (
                    not isinstance(call_id, str)
                    or _TOOL_USE_ID.fullmatch(call_id) is None
                    or call_id in ids
                    or not isinstance(name, str)
                    or not name
                ):
                    raise ValueError("Invalid Converse tool identifier")
                ids.add(call_id)
                calls.append(ToolCall(call_id, name, args if isinstance(args, dict) else None))
            elif "text" in block:
                value = block["text"]
                if not isinstance(value, str):
                    raise ValueError("Invalid Converse text")
                text.append(value)
            elif "reasoningContent" not in block or not isinstance(block["reasoningContent"], dict):
                raise ValueError("Unsupported Converse content block")
        if (stop == "tool_use") != bool(calls) or (not calls and not "".join(text).strip()):
            raise ValueError("Incomplete completion")
        usage = _tokens_of(
            envelope.get("usage"),
            ("inputTokens", "cacheReadInputTokens", "cacheWriteInputTokens"),
            "outputTokens",
            ("cacheReadInputTokens",),
        )
        return Step(None if calls else "".join(text), calls, usage, content)
