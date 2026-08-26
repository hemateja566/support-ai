"""Central configuration loaded from environment variables (.env supported)."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

try:
    from dotenv import load_dotenv

    load_dotenv()
except ImportError:  # pragma: no cover - dotenv is optional
    pass

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
DATA_DIR = PROJECT_ROOT / "data"
KB_DIR = PROJECT_ROOT / "knowledge-base"


def _get(name: str, default: str = "") -> str:
    return os.environ.get(name, default)


@dataclass(frozen=True)
class Settings:
    # Hugging Face Inference (OpenAI-compatible router)
    hf_token: str = field(default_factory=lambda: _get("HF_TOKEN", ""))
    hf_model: str = field(
        default_factory=lambda: _get("HF_MODEL", "meta-llama/Llama-3.1-8B-Instruct")
    )
    hf_base_url: str = field(
        default_factory=lambda: _get("HF_BASE_URL", "https://router.huggingface.co/v1")
    )
    llm_timeout_s: float = field(default_factory=lambda: float(_get("LLM_TIMEOUT_S", "60")))
    max_retries: int = field(default_factory=lambda: int(_get("MAX_RETRIES", "2")))

    # Determinism
    temperature_classify: float = field(default_factory=lambda: float(_get("TEMPERATURE_CLASSIFY", "0.0")))
    temperature_summarise: float = field(default_factory=lambda: float(_get("TEMPERATURE_SUMMARISE", "0.0")))
    seed: int = field(default_factory=lambda: int(_get("SEED", "42")))
    response_cache_ttl_s: int = field(default_factory=lambda: int(_get("RESPONSE_CACHE_TTL_S", "3600")))

    # Behaviour switches
    allow_llm_fallback_heuristics: bool = field(
        default_factory=lambda: _get("ALLOW_LLM_FALLBACK_HEURISTICS", "true").lower() == "true"
    )

    @property
    def llm_enabled(self) -> bool:
        """True when a token is present and the user has not disabled LLM usage."""
        return bool(self.hf_token) and _get("DISABLE_LLM", "false").lower() != "true"


SETTINGS = Settings()

# Reference time for "last 90 days" style queries. The mock dataset is frozen in
# time; using wall-clock now would make every ticket ancient. We anchor to the
# newest ticket timestamp in the dataset instead.
def dataset_reference_time() -> str:
    import json

    tickets = json.loads((DATA_DIR / "tickets.json").read_text(encoding="utf-8"))
    return max(t["created_at"] for t in tickets)
