"""Single entry point for the evaluation harness (Task 3).

Usage:
    python evals/run.py                 # writes eval_report.json + eval_report.md
    python evals/run.py --quick         # skips LLM-judge cases (offline CI mode)

Exit code: 0 if overall pass-rate >= threshold, else 1 (CI-friendly).
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(ROOT / "src"))

import json  # noqa: E402

from judges import Harness, summarise, write_report  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="Run the eval harness")
    parser.add_argument("--quick", action="store_true", help="skip LLM-dependent judge cases")
    parser.add_argument("--threshold", type=float, default=0.6)
    args = parser.parse_args()

    from support_ai.config import SETTINGS
    from support_ai.prompts import registry as prompts

    harness = Harness()
    import cases_triage
    import cases_brief

    cases_brief.build_brief_cases(harness)   # brief first: warms any caches deterministically? (order-independent)
    cases_triage.build_triage_cases(harness)

    meta = {
        "engine": "llm" if SETTINGS.llm_enabled else "heuristic-fallback",
        "model": SETTINGS.hf_model if SETTINGS.llm_enabled else "n/a",
        "mode": "quick" if args.quick else "full",
        "prompt_versions": {p.name: p.version for p in (
            prompts.TRIAGE_CLASSIFY, prompts.TRIAGE_RESPONSE,
            prompts.RISK_FLAGS, prompts.EXEC_SUMMARY, prompts.TALKING_POINTS,
        )},
    }

    results = harness.results
    write_report(results, str(ROOT / "eval_report.json"), str(ROOT / "eval_report.md"), meta=meta)

    s = summarise(results)
    print(json.dumps(s, indent=2))
    print(f"\nReport written to eval_report.json / eval_report.md")
    passed_ratio = s["passed"] / max(1, s["total_cases"])
    return 0 if passed_ratio >= args.threshold else 1


if __name__ == "__main__":
    raise SystemExit(main())
