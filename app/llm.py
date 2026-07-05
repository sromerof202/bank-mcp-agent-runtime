"""Thin async wrapper around a local Ollama server."""
from __future__ import annotations

import httpx

from .settings import get_settings

OLLAMA_DOWN_MESSAGE = (
    "Ollama is not running. Start it with `ollama serve` and pull the model "
    "with `ollama pull gemma3:4b`."
)


class OllamaUnavailable(RuntimeError):
    """Raised when the Ollama server cannot be reached."""


class OllamaClient:
    def __init__(self) -> None:
        s = get_settings()
        self.base_url = s.ollama_base_url.rstrip("/")
        self.model = s.ollama_model
        self.timeout = s.ollama_timeout_s

    async def available(self) -> bool:
        try:
            async with httpx.AsyncClient(timeout=3.0) as client:
                r = await client.get(f"{self.base_url}/api/tags")
                return r.status_code == 200
        except httpx.HTTPError:
            return False

    async def generate(self, prompt: str, system: str | None = None) -> str:
        """Return a completion, raising OllamaUnavailable on connection failure."""
        payload: dict[str, object] = {
            "model": self.model,
            "prompt": prompt,
            "stream": False,
        }
        if system:
            payload["system"] = system
        try:
            async with httpx.AsyncClient(timeout=self.timeout) as client:
                r = await client.post(f"{self.base_url}/api/generate", json=payload)
                r.raise_for_status()
                return r.json().get("response", "").strip()
        except httpx.HTTPError as exc:  # connection refused, timeout, 4xx/5xx
            raise OllamaUnavailable(OLLAMA_DOWN_MESSAGE) from exc
