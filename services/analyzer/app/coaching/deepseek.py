"""Minimal DeepSeek chat client that returns the model's reply as parsed JSON.

The API key is read from the DEEPSEEK_API_KEY environment variable.
"""

import json
import os
from collections.abc import Callable
from typing import Any

import httpx

DEFAULT_BASE_URL = "https://api.deepseek.com"
# "deepseek-flash" is DeepSeek's alias for its current Flash model (V4.1 Flash).
DEFAULT_MODEL = "deepseek-flash"

Messages = list[dict[str, str]]
# Coaching code depends on this function type, so tests can pass a fake.
CompleteJSON = Callable[[Messages], dict[str, Any]]


class DeepSeekError(RuntimeError):
    """DeepSeek failed or returned something that is not a JSON object."""


class DeepSeekClient:
    def __init__(
        self,
        api_key: str | None = None,
        model: str = DEFAULT_MODEL,
        base_url: str = DEFAULT_BASE_URL,
        timeout_s: float = 30.0,
        thinking: bool = False,
        http: httpx.Client | None = None,
    ):
        self._api_key = api_key or os.environ.get("DEEPSEEK_API_KEY")
        if not self._api_key:
            raise DeepSeekError("DEEPSEEK_API_KEY is not set")
        self.model = model
        self.thinking = thinking
        self._http = http or httpx.Client(base_url=base_url, timeout=timeout_s)

    def complete_json(self, messages: Messages) -> dict[str, Any]:
        """Send messages and return the reply parsed as a JSON object.

        DeepSeek's JSON mode guarantees valid JSON, not a particular schema, so
        the prompt must describe the schema and the caller must validate it.
        """
        body = {
            "model": self.model,
            "messages": messages,
            "response_format": {"type": "json_object"},
            "thinking": {"type": "enabled" if self.thinking else "disabled"},
        }
        try:
            response = self._http.post(
                "/chat/completions",
                json=body,
                headers={"Authorization": f"Bearer {self._api_key}"},
            )
            response.raise_for_status()
        except httpx.HTTPError as error:
            raise DeepSeekError(f"DeepSeek request failed: {error}") from error

        try:
            content = response.json()["choices"][0]["message"]["content"]
            parsed = json.loads(content)
        except (KeyError, IndexError, TypeError, ValueError) as error:
            raise DeepSeekError("DeepSeek reply was not valid JSON") from error
        if not isinstance(parsed, dict):
            raise DeepSeekError("DeepSeek reply was JSON but not an object")
        return parsed
