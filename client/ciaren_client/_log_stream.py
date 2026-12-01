"""Decode the server's run-log stream in both SDK clients."""

from __future__ import annotations

import json
from typing import Any


def log_stream_ended(line: str) -> bool:
    """Recognize the server's terminal events before reading their payloads."""
    if not line.startswith("event:"):
        return False
    event = line.removeprefix("event:").strip()
    if event == "error":
        raise TimeoutError("Timed out waiting for run completion")
    return event == "done"


def parse_log_entry(line: str) -> dict[str, Any]:
    payload = line.removeprefix("data:").strip()
    try:
        return json.loads(payload)
    except json.JSONDecodeError:
        return {"raw": payload}
