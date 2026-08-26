# Prompt Changelog

All prompt changes must bump the version in `registry.py` and add an entry here.
Eval reports record the prompt version used, so history stays auditable.

## triage.classify
- **1.2.0** (2026-08-26) — Added anti-gaming rule: marketing urgency words alone no longer imply P1; added explicit "most probable interpretation" instruction for ambiguous tickets. Tightened JSON-only output contract.
- **1.1.0** (2026-08-26) — Added product enum to constrain `product` field; clarified urgency rubric with impact-based examples.
- **1.0.0** (2026-08-26) — Initial version.

## triage.first_response
- **1.1.0** (2026-08-26) — Enforced 80–150 word length and "no invented facts" constraint; KB context explicitly optional.
- **1.0.0** (2026-08-26) — Initial version.

## brief.risk_flags
- **1.0.0** (2026-08-26) — Initial version. Verbatim-quote requirement enforced by post-validation (see evals/judges).

## brief.exec_summary
- **1.0.0** (2026-08-26) — Initial version.

## brief.talking_points
- **1.0.0** (2026-08-26) — Initial version.
