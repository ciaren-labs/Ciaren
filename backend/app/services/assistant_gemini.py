# SPDX-License-Identifier: AGPL-3.0-only
"""Native Gemini GenerateContent wire codec; transport and credentials stay with the assistant."""

import json
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from app.services.assistant_provider import Message, Step, Tool

# Gemini 4 requires a thinking level; respect each model's documented default.
_THINKING_DEFAULT = {
    "gemini-4-hydrogen": "high",
    "gemini-4-neon": "high",
    "gemini-4-argon": "medium",
    "gemini-4-carbon": "medium",
}


def _tool_outputs(model_content: dict[str, Any]) -> dict[str, tuple[str, str | None]]:
    return {
        f"gemini-call-{i}": (call["name"], call.get("id"))
        for i, part in enumerate(model_content["parts"])
        if (call := part.get("functionCall")) is not None
    }


class GeminiGenerateContent:
    def build(
        self,
        model: str,
        effort: str,
        system: str,
        messages: list["Message"],
        tools: list["Tool"] | None,
        max_output: int,
    ) -> dict[str, Any]:
        contents: list[dict[str, Any]] = []
        last_calls: dict[str, tuple[str, str | None]] = {}
        results: list[dict[str, Any]] | None = None
        for message in messages:
            role = message["role"]
            if role == "assistant":
                # Never recreate or merge signed parts. Google validates their original position.
                echoed = message["echo"]
                contents.append(echoed)
                last_calls = _tool_outputs(echoed)
                results = None
            elif role == "tool":
                if results is None:
                    results = []
                    contents.append({"role": "user", "parts": results})
                name, wire_id = last_calls[message["call_id"]]
                raw = message["content"]
                try:
                    value = json.loads(raw)
                except ValueError:
                    # The shared transcript compactor can emit a plain text marker.
                    value = raw
                response = {"name": name, "response": {"output": value}}
                if wire_id is not None:
                    response["id"] = wire_id
                results.append({"functionResponse": response})
            else:
                contents.append({"role": "user", "parts": [{"text": message["content"]}]})
                last_calls = {}
                results = None

        config: dict[str, Any] = {"candidateCount": 1, "maxOutputTokens": max_output}
        chosen_effort = _THINKING_DEFAULT.get(model) if effort == "default" else effort
        if chosen_effort is not None:
            config["thinkingConfig"] = {"thinkingLevel": chosen_effort}
        if tools is None:
            config["responseMimeType"] = "application/json"
        body: dict[str, Any] = {
            "systemInstruction": {"parts": [{"text": system}]},
            "contents": contents,
            "generationConfig": config,
        }
        if tools:
            body["tools"] = [
                {
                    "functionDeclarations": [
                        {
                            "name": tool["name"],
                            "description": tool["description"],
                            "parametersJsonSchema": tool["parameters"],
                        }
                        for tool in tools
                    ],
                }
            ]
        return body

    def parse(self, envelope: dict[str, Any]) -> "Step":
        from app.services.assistant_provider import Step, ToolCall, Usage, _arguments

        candidates = envelope["candidates"]
        if not isinstance(candidates, list) or len(candidates) != 1 or not isinstance(candidates[0], dict):
            raise ValueError("Incomplete completion")
        candidate = candidates[0]
        if candidate.get("finishReason") != "STOP":
            raise ValueError("Incomplete completion")
        content = candidate["content"]
        if (
            not isinstance(content, dict)
            or content.get("role") != "model"
            or not isinstance(content.get("parts"), list)
        ):
            raise ValueError("Invalid content")

        calls: list[ToolCall] = []
        text: list[str] = []
        for i, part in enumerate(content["parts"]):
            if not isinstance(part, dict) or not part.keys() <= {
                "text",
                "thought",
                "thoughtSignature",
                "functionCall",
                "partMetadata",
            }:
                raise ValueError("Invalid content part")
            if "functionCall" in part:
                call = part["functionCall"]
                if not isinstance(call, dict) or not isinstance(call.get("name"), str) or not call["name"]:
                    raise ValueError("Invalid function call")
                if "id" in call and (not isinstance(call["id"], str) or not call["id"]):
                    raise ValueError("Invalid function call ID")
                # Google may omit ids. Use stable part indices internally and echo its real ID only if supplied.
                calls.append(ToolCall(f"gemini-call-{i}", call["name"], _arguments(call.get("args", {}))))
            elif not part.get("thought") and "text" in part:
                if not isinstance(part["text"], str):
                    raise ValueError("Invalid text part")
                text.append(part["text"])

        metadata = envelope.get("usageMetadata")
        if not isinstance(metadata, dict):
            metadata = {}
        input_tokens = int(metadata.get("promptTokenCount") or 0) + int(metadata.get("toolUsePromptTokenCount") or 0)
        output_tokens = int(metadata.get("candidatesTokenCount") or 0) + int(metadata.get("thoughtsTokenCount") or 0)
        # totalTokenCount includes all request components. Count any remaining overhead toward the budget too.
        output_tokens = max(output_tokens, int(metadata.get("totalTokenCount") or 0) - input_tokens)
        usage = Usage(
            input_tokens,
            output_tokens,
            min(int(metadata.get("cachedContentTokenCount") or 0), input_tokens),
            int(metadata.get("thoughtsTokenCount") or 0),
        )
        return Step("".join(text) if text and not calls else None, calls, usage, content)
