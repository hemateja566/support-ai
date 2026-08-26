"""Minimal OpenAI-compatible client for the Hugging Face Inference router.

Handles: chat completions, SSE streaming, retries with backoff, and robust
JSON extraction from model output (models often wrap JSON in prose or fences).
"""
from __future__ import annotations

import json
import logging
import re
import time
import uuid
from dataclasses import dataclass, field
from typing import Callable, Generator, Iterable

import requests

from .config import SETTINGS

log = logging.getLogger(__name__)

_JSON_BLOCK_RE = re.compile(r"```(?:json)?\s*(.*?)\s*```", re.DOTALL)


class LLMUnavailableError(RuntimeError):
    """Raised when the LLM cannot be reached or no token is configured."""


@dataclass
class ChatMessage:
    role: str
    content: str


@dataclass
class LLMResponse:
    content: str
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    latency_s: float = 0.0
    model: str = ""


class LLMClient:
    """Thin wrapper over POST {base_url}/chat/completions."""

    def __init__(self, settings=SETTINGS) -> None:
        self.settings = settings
        self._cache: dict[str, LLMResponse] = {}

    @property
    def enabled(self) -> bool:
        return self.settings.llm_enabled

    # ------------------------------------------------------------------ sync
    def complete(
        self,
        messages: list[dict] | list[ChatMessage],
        *,
        temperature: float = 0.0,
        max_tokens: int = 900,
        seed: int | None = None,
        cache_key_extra: str = "",
    ) -> LLMResponse:
        if not self.enabled:
            raise LLMUnavailableError("HF_TOKEN missing or DISABLE_LLM set")

        norm = [m if isinstance(m, dict) else {"role": m.role, "content": m.content} for m in messages]
        key = json.dumps([norm, temperature, max_tokens, seed, cache_key_extra], sort_keys=True)
        cached = self._cache.get(key)
        if cached is not None:
            return cached

        payload = {
            "model": self.settings.hf_model,
            "messages": norm,
            "temperature": temperature,
            "max_tokens": max_tokens,
            "stream": False,
        }
        if seed is not None:
            payload["seed"] = seed

        last_err: Exception | None = None
        for attempt in range(self.settings.max_retries + 1):
            started = time.perf_counter()
            try:
                resp = requests.post(
                    f"{self.settings.hf_base_url}/chat/completions",
                    headers=self._headers(),
                    json=payload,
                    timeout=self.settings.llm_timeout_s,
                )
                if resp.status_code == 503:
                    raise LLMUnavailableError(f"model loading (503): {resp.text[:200]}")
                resp.raise_for_status()
                body = resp.json()
                choice = body["choices"][0]["message"]["content"] or ""
                usage = body.get("usage") or {}
                out = LLMResponse(
                    content=choice,
                    prompt_tokens=usage.get("prompt_tokens"),
                    completion_tokens=usage.get("completion_tokens"),
                    latency_s=time.perf_counter() - started,
                    model=body.get("model", self.settings.hf_model),
                )
                self._cache[key] = out
                return out
            except Exception as err:  # noqa: BLE001 - retry any transport/model error
                last_err = err
                wait = 2**attempt * 1.5
                log.warning("LLM attempt %d failed (%s); retrying in %.1fs", attempt + 1, err, wait)
                time.sleep(wait)
        raise LLMUnavailableError(f"LLM call failed after retries: {last_err}")

    # -------------------------------------------------------------- streaming
    def stream(
        self,
        messages: list[dict],
        *,
        temperature: float = 0.0,
        max_tokens: int = 900,
        seed: int | None = None,
    ) -> Generator[str, None, None]:
        """Yield incremental text deltas via SSE."""
        if not self.enabled:
            raise LLMUnavailableError("HF_TOKEN missing or DISABLE_LLM set")
        payload = {
            "model": self.settings.hf_model,
            "messages": [m if isinstance(m, dict) else {"role": m.role, "content": m.content} for m in messages],
            "temperature": temperature,
            "max_tokens": max_tokens,
            "stream": True,
        }
        if seed is not None:
            payload["seed"] = seed
        with requests.post(
            f"{self.settings.hf_base_url}/chat/completions",
            headers=self._headers(),
            json=payload,
            timeout=self.settings.llm_timeout_s,
            stream=True,
        ) as resp:
            resp.raise_for_status()
            for line in resp.iter_lines(decode_unicode=True):
                if not line or not line.startswith("data:"):
                    continue
                chunk = line[len("data:") :].strip()
                if chunk == "[DONE]":
                    break
                try:
                    delta = json.loads(chunk)["choices"][0]["delta"].get("content")
                except (json.JSONDecodeError, KeyError, IndexError):
                    continue
                if delta:
                    yield delta

    def _headers(self) -> dict:
        return {
            "Authorization": f"Bearer {self.settings.hf_token}",
            "Content-Type": "application/json",
        }


# --------------------------------------------------------------------- utils
def extract_json(text: str) -> dict:
    """Best-effort extraction of a JSON object from raw model output."""
    fence = _JSON_BLOCK_RE.search(text)
    candidates = [fence.group(1)] if fence else []
    start = text.find("{")
    while start != -1:
        candidates.append(text[start:])
        start = text.find("{", start + 1)
    candidates.append(text)
    for cand in candidates:
        try:
            parsed = json.loads(cand)
            if isinstance(parsed, dict):
                return parsed
        except json.JSONDecodeError:
            continue
    raise ValueError(f"No valid JSON object found in model output: {text[:200]!r}")


def request_id() -> str:
    return uuid.uuid4().hex[:12]


def consume_stream(gen: Iterable[str], sink: Callable[[str], None]) -> str:
    parts: list[str] = []
    for delta in gen:
        parts.append(delta)
        sink(delta)
    return "".join(parts)


_default_client: LLMClient | None = None


def get_client() -> LLMClient:
    global _default_client
    if _default_client is None:
        _default_client = LLMClient()
    return _default_client
