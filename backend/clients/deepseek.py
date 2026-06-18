"""DeepSeek client — OpenAI-compatible chat completions with tool-calling.

The orchestrator uses this to decide which pipeline tool to call next and to
narrate results. DeepSeek's HTTP API is OpenAI-compatible:

    POST https://api.deepseek.com/chat/completions

Synchronous by design; the orchestrator calls it via ``asyncio.to_thread`` so the
SSE event loop is never blocked. ``available()`` lets the orchestrator skip the
network entirely (DEMO_MODE or missing key) and fall back to its deterministic
planner; ``chat_completion`` raises on any failure so the same fallback triggers.
"""

from __future__ import annotations

import logging
from typing import Optional

import app_config

logger = logging.getLogger(__name__)

DEEPSEEK_URL   = "https://api.deepseek.com/chat/completions"
DEEPSEEK_MODEL = "deepseek-chat"


def available() -> bool:
    """True if a live DeepSeek call should be attempted."""
    return bool(app_config.DEEPSEEK_API_KEY) and not app_config.DEMO_MODE


def chat_completion(
    messages: list[dict],
    tools: Optional[list[dict]] = None,
    tool_choice: str = "auto",
    temperature: float = 0.3,
    timeout_s: float = 60.0,
) -> dict:
    """Call DeepSeek chat completions and return the assistant message dict.

    Returns the ``choices[0].message`` object: ``{role, content, tool_calls?}``
    where each tool call is ``{id, type, function: {name, arguments(json str)}}``.

    Raises:
        RuntimeError if ``requests`` is unavailable or the key is missing.
        requests.HTTPError / network errors propagate so the caller can fall back.
    """
    try:
        import requests
    except ImportError as exc:  # pragma: no cover - requests is a transitive dep
        raise RuntimeError("requests not installed; cannot call DeepSeek") from exc

    if not app_config.DEEPSEEK_API_KEY:
        raise RuntimeError("DEEPSEEK_API_KEY not set")

    payload: dict = {
        "model":       DEEPSEEK_MODEL,
        "messages":    messages,
        "temperature": temperature,
        "stream":      False,
    }
    if tools:
        payload["tools"]       = tools
        payload["tool_choice"] = tool_choice

    resp = requests.post(
        DEEPSEEK_URL,
        headers={
            "Authorization": f"Bearer {app_config.DEEPSEEK_API_KEY}",
            "Content-Type":  "application/json",
        },
        json=payload,
        timeout=timeout_s,
    )
    resp.raise_for_status()
    data = resp.json()
    return data["choices"][0]["message"]
