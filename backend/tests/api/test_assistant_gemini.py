"""Replay documented Gemini response shapes without credentials or network access."""

from copy import deepcopy

import pytest

from app.services.assistant_gemini import GeminiGenerateContent
from app.services.assistant_provider import Usage

CODEC = GeminiGenerateContent()
MODEL = "gemini-4-hydrogen"
PROMPT = {"role": "user", "content": "Build an orders join."}
TOOLS = [
    {
        "name": "preview",
        "description": "Preview a flow.",
        "parameters": {
            "type": "object",
            "properties": {"node": {"type": "string"}},
            "required": ["node"],
            "additionalProperties": False,
        },
    }
]


def candidate(parts, finish="STOP", **extra):
    return {"candidates": [{"finishReason": finish, "content": {"role": "model", "parts": parts}}], **extra}


def tool_result(call, value):
    return {"role": "tool", "call_id": call.id, "name": call.name, "content": value}


def test_gemini_round_trip_preserves_signed_model_parts_and_groups_parallel_results():
    first_payload = candidate(
        [
            {"text": "thinking", "thought": True},
            {"functionCall": {"name": "preview", "args": {"node": "orders"}}, "thoughtSignature": "opaque-A"},
            {"functionCall": {"name": "preview", "args": {"node": "catalog"}, "id": "vendor-2"}},
        ],
        usageMetadata={
            "promptTokenCount": 8,
            "cachedContentTokenCount": 5,
            "candidatesTokenCount": 3,
            "thoughtsTokenCount": 2,
            "totalTokenCount": 14,
        },
    )
    before = deepcopy(first_payload)
    first = CODEC.parse(first_payload)
    assert first.text is None and first.usage == Usage(8, 6, cached_input_tokens=5, reasoning_tokens=2)
    assert [call.arguments for call in first.tool_calls] == [{"node": "orders"}, {"node": "catalog"}]
    assert len({call.id for call in first.tool_calls}) == 2
    history = [
        PROMPT,
        {"role": "assistant", "echo": first.echo},
        tool_result(first.tool_calls[0], '{"rows": 10}'),
        tool_result(first.tool_calls[1], '{"rows": 8}'),
    ]
    body = CODEC.build(MODEL, "low", "Use only flow tools.", history, TOOLS, 4096)
    assert body["contents"] == [
        {"role": "user", "parts": [{"text": PROMPT["content"]}]},
        first_payload["candidates"][0]["content"],
        {
            "role": "user",
            "parts": [
                {"functionResponse": {"name": "preview", "response": {"output": {"rows": 10}}}},
                {"functionResponse": {"name": "preview", "id": "vendor-2", "response": {"output": {"rows": 8}}}},
            ],
        },
    ]
    assert "model" not in body
    assert body["generationConfig"] == {
        "candidateCount": 1,
        "maxOutputTokens": 4096,
        "thinkingConfig": {"thinkingLevel": "low"},
    }
    assert body["tools"][0]["functionDeclarations"][0]["parametersJsonSchema"] == TOOLS[0]["parameters"]
    assert first_payload == before

    second = CODEC.parse(candidate([{"functionCall": {"name": "finish", "args": {}}, "thoughtSignature": "opaque-B"}]))
    history.extend([{"role": "assistant", "echo": second.echo}, tool_result(second.tool_calls[0], "{}")])
    follow_up = CODEC.build(MODEL, "low", "Use only flow tools.", history, TOOLS, 4096)
    assert follow_up["contents"][:3] == body["contents"]
    assert follow_up["contents"][3] == second.echo
    assert CODEC.parse(candidate([{"text": "internal", "thought": True}, {"text": "Done."}])).text == "Done."


@pytest.mark.parametrize(("model", "effort"), [(MODEL, "high"), ("gemini-4-argon", "medium")])
def test_gemini_one_shot_guides_ask_for_json_without_tools(model, effort):
    body = CODEC.build(model, "default", "Pick a guide.", [PROMPT], None, 2048)
    assert body["systemInstruction"] == {"parts": [{"text": "Pick a guide."}]}
    assert body["generationConfig"] == {
        "candidateCount": 1,
        "maxOutputTokens": 2048,
        "responseMimeType": "application/json",
        "thinkingConfig": {"thinkingLevel": effort},
    }
    assert "tools" not in body
    reply = CODEC.parse(candidate([{"text": '{"selection": 1}'}]))
    assert reply.text == '{"selection": 1}' and reply.tool_calls == []


@pytest.mark.parametrize(
    "reply",
    [
        candidate([{"text": "{partial"}], "MAX_TOKENS"),
        candidate([], "SAFETY"),
        {"candidates": []},
        candidate([{"fileData": {"fileUri": "gs://unexpected"}}]),
        candidate([{"functionCall": {"args": {"not": "valid"}}}]),
    ],
)
def test_gemini_rejects_incomplete_and_unexpected_wire_replies(reply):
    with pytest.raises(ValueError):
        CODEC.parse(reply)
