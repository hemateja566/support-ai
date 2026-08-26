"""Sample run for Tasks 1 & 2 — the demo used in the Loom walkthrough.

Usage: python scripts/sample_run.py
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from support_ai import triage_ticket, generate_account_brief, SETTINGS  # noqa: E402


def banner(text: str) -> None:
    print(f"\n{'=' * 70}\n{text}\n{'=' * 70}")


def main() -> None:
    mode = "LLM + retrieval" if SETTINGS.llm_enabled else "heuristic fallback (no HF_TOKEN)"
    print(f"Engine mode: {mode}")

    banner("TASK 1 — Ticket triage (real ticket TKT-10013)")
    result = triage_ticket(
        subject="Billing question about SecureVault invoice",
        body=("Hi, I have a question about our latest invoice (Invoice #49829). We were charged "
              "for 282 seats but only have 275 active users. Could you clarify the billing logic "
              "and process a credit if applicable?"),
        ticket_id="TKT-10013",
    )
    print(json.dumps(json.loads(result.model_dump_json()), indent=2))

    banner("TASK 2 — Account brief for ACC-3336 (Omni Consumer Products)")
    brief = generate_account_brief("ACC-3336")
    print(json.dumps(json.loads(brief.model_dump_json()), indent=2))


if __name__ == "__main__":
    main()
