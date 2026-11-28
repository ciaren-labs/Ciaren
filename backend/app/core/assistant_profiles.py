# SPDX-License-Identifier: AGPL-3.0-only
"""Closed provider/model contracts. Destinations and capabilities are operator-independent."""

import re
from dataclasses import dataclass
from typing import Literal

OPENAI_MODELS = ("gpt-6.2-sol", "gpt-6-luna", "gpt-6.1-terra", "gpt-6.2-astra")
ANTHROPIC_MODELS = ("claude-sonnet-5-5", "claude-haiku-5-5", "claude-opus-5-5", "claude-fable-5-2")
OPENCODE_MODELS = ("minimax-m3", "glm-5.3-flash", "kimi-k3.1-pro")

GEMINI_MODELS = ("gemini-4-hydrogen", "gemini-3.5-flash-lite", "gemini-4-neon", "gemini-4-argon")
BEDROCK_MODELS = ("us.amazon.nova-2-lite-v1:0", "us.anthropic.claude-sonnet-5-5", "us.openai.gpt-6-luna")

Provider = Literal["openai", "anthropic", "deepseek", "opencode", "gemini", "bedrock"]


@dataclass(frozen=True)
class Profile:
    label: str
    url: str
    models: tuple[str, ...]
    efforts: tuple[str, ...]
    # Models enabled for tool calling on this provider's API protocol.
    tools: tuple[str, ...] = ()
    # Accepted for existing configurations, but not offered for new keys.
    legacy: tuple[str, ...] = ()


PROFILES: dict[str, Profile] = {
    "openai": Profile(
        "OpenAI",
        "https://api.openai.com/v1/responses",
        OPENAI_MODELS,
        ("low", "medium", "high"),
        (*OPENAI_MODELS, "gpt-5-mini", "gpt-5"),
        legacy=("gpt-5-mini", "gpt-5"),
    ),
    "anthropic": Profile(
        "Anthropic",
        "https://api.anthropic.com/v1/messages",
        ANTHROPIC_MODELS,
        ("low", "medium", "high"),
        (*ANTHROPIC_MODELS, "claude-sonnet-4-6"),
        legacy=("claude-sonnet-4-6",),
    ),
    "deepseek": Profile(
        "DeepSeek",
        "https://api.deepseek.com/chat/completions",
        ("deepseek-flash", "deepseek-v4-pro"),
        ("low", "high", "max", "none"),
        ("deepseek-flash", "deepseek-v4-pro"),
    ),
    "opencode": Profile(
        "OpenCode Console",
        "https://opencode.ai/inference/openai/v1/chat/completions",
        OPENCODE_MODELS,
        (),
        legacy=("minimax-m2.7", "kimi-k2.6"),
    ),
    "gemini": Profile(
        "Google Gemini",
        "https://generativelanguage.googleapis.com/v1beta/models",
        GEMINI_MODELS,
        ("low", "medium", "high"),
        GEMINI_MODELS,
    ),
    "bedrock": Profile(
        "AWS Bedrock (US)",
        "https://bedrock-runtime.us-east-1.amazonaws.com/model",
        BEDROCK_MODELS,
        (),
        BEDROCK_MODELS,
    ),
}


# A model name typed by the user: it only selects a model at the provider's fixed URL.
CUSTOM_MODEL = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:/-]{0,99}")


# IDs in a URL path must be a single segment, never a URL, ARN or resource path.
PATH_MODEL = {
    "gemini": re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,99}"),
    "bedrock": re.compile(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,99}"),
}


def valid_model(provider: str, model: str) -> bool:
    return PATH_MODEL.get(provider, CUSTOM_MODEL).fullmatch(model) is not None


def supports_tools(provider: str, model: str) -> bool:
    """Known models use tool calling only when a codec test covers it; a model
    the user typed is newer than this list, so tool calling is attempted."""
    spec = PROFILES[provider]
    return model in spec.tools or model not in (*spec.models, *spec.legacy)
