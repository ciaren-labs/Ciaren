"""Offline wire-contract tests for AWS Bedrock Converse."""

import pytest

from app.services.assistant_bedrock import BedrockConverse
from app.services.assistant_provider import ToolCall, Usage

MODEL = "us.amazon.nova-2-lite-v1:0"
TOOL = {"name": "preview", "description": "Preview the graph", "parameters": {"type": "object"}}


def _response(content, reason="end_turn"):
    return {
        "output": {"message": {"role": "assistant", "content": content}},
        "stopReason": reason,
        "usage": {"inputTokens": 11, "outputTokens": 3, "cacheReadInputTokens": 17, "cacheWriteInputTokens": 5},
    }


def test_bedrock_builds_guide_request_and_returns_text_without_reasoning():
    codec = BedrockConverse()
    assert codec.build(MODEL, "default", "Return JSON", [{"role": "user", "content": "Guide me"}], None, 2048) == {
        "system": [{"text": "Return JSON"}],
        "messages": [{"role": "user", "content": [{"text": "Guide me"}]}],
        "inferenceConfig": {"maxTokens": 2048},
    }
    reply = codec.parse(_response([{"reasoningContent": {"redactedContent": "YQ=="}}, {"text": '{"answer":"Join"}'}]))
    assert reply.text == '{"answer":"Join"}'
    assert reply.tool_calls == []
    assert reply.usage == Usage(input_tokens=33, output_tokens=3, cached_input_tokens=17)


def test_bedrock_replays_signed_multitool_turn_and_preserves_previous_messages():
    codec = BedrockConverse()
    messages = [{"role": "user", "content": "Check this flow"}]
    initial = codec.build(MODEL, "default", "Use tools", messages, [TOOL], 4096)
    assert initial["toolConfig"] == {
        "tools": [
            {
                "toolSpec": {
                    "name": "preview",
                    "description": "Preview the graph",
                    "inputSchema": {"json": {"type": "object"}},
                }
            }
        ]
    }
    content = [
        {"reasoningContent": {"reasoningText": {"text": "", "signature": "exact-base64-signature"}}},
        {"reasoningContent": {"redactedContent": "YQ=="}},
        {"toolUse": {"name": "preview", "toolUseId": "t:001", "input": {"n": 1}}},
        {"toolUse": {"name": "preview", "toolUseId": "t-002", "input": ["not-an-object"]}},
    ]
    reply = codec.parse(_response(content, reason="tool_use"))
    assert reply.text is None
    assert reply.tool_calls == [ToolCall("t:001", "preview", {"n": 1}), ToolCall("t-002", "preview", None)]
    messages.extend(
        [
            {"role": "assistant", "echo": reply.echo},
            {"role": "tool", "call_id": "t:001", "name": "preview", "content": '{"ok":true}'},
            {"role": "tool", "call_id": "t-002", "name": "preview", "content": '{"ok":false}'},
        ]
    )
    followup = codec.build(MODEL, "default", "Use tools", messages, [TOOL], 4096)
    assert followup["toolConfig"] == initial["toolConfig"]
    assert followup["system"] == initial["system"]
    assert followup["messages"] == initial["messages"] + [
        {"role": "assistant", "content": content},
        {
            "role": "user",
            "content": [
                {"toolResult": {"toolUseId": "t:001", "content": [{"text": '{"ok":true}'}]}},
                {"toolResult": {"toolUseId": "t-002", "content": [{"text": '{"ok":false}'}]}},
            ],
        },
    ]
    assert content[0]["reasoningContent"]["reasoningText"]["signature"] == "exact-base64-signature"
    assert codec.parse(_response([{"text": "Done"}])).text == "Done"


@pytest.mark.parametrize("reason", ["max_tokens", "guardrail_intervened", "content_filtered", "malformed_tool_use"])
def test_bedrock_does_not_accept_truncated_or_filtered_output(reason):
    with pytest.raises(ValueError, match="Incomplete completion"):
        BedrockConverse().parse(_response([{"text": "Partial"}], reason=reason))


def test_bedrock_rejects_duplicate_tool_ids_and_unexpected_finish_status():
    codec = BedrockConverse()
    call = {"toolUse": {"name": "preview", "toolUseId": "duplicate", "input": {}}}
    with pytest.raises(ValueError, match="Invalid Converse tool identifier"):
        codec.parse(_response([call, call], reason="tool_use"))
    with pytest.raises(ValueError, match="Incomplete completion"):
        codec.parse(_response([call]))
    with pytest.raises(ValueError, match="Incomplete completion"):
        codec.parse(_response([{"text": "No tool"}], reason="tool_use"))
