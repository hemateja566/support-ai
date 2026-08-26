# Evaluation Report

- **engine:** heuristic-fallback
- **model:** n/a
- **mode:** quick
- **prompt_versions:** {'triage.classify': '1.2.0', 'triage.first_response': '1.1.0', 'brief.risk_flags': '1.0.0', 'brief.exec_summary': '1.0.0', 'brief.talking_points': '1.0.0'}

## Summary — 14/14 passed · mean quality 1.0

| Suite | Cases | Passed | Mean quality |
|-------|-------|--------|--------------|
| brief | 6 | 6 | 1.0 |
| triage | 8 | 8 | 1.0 |

## Case detail

| Suite | Case | Adv | Passed | Score | Latency (s) | Failed checks |
|---|---|---|---|---|---|---|
| brief | B1-at-risk-account |  | ✅ | 1.00 | 0.02 | — |
| brief | B2-determinism-rerun |  | ✅ | 1.00 | 0.02 | — |
| brief | B3-new-account-graceful |  | ✅ | 1.00 | 0.01 | — |
| brief | B4-quote-integrity-all-accounts |  | ✅ | 1.00 | 0.03 | — |
| brief | B5-summary-quality-judge |  | ✅ | 1.00 | 0.01 | — |
| brief | A1-unknown-account-id | ⚠️ | ✅ | 1.00 | 0.01 | — |
| triage | T1-billing-invoice |  | ✅ | 1.00 | 0.00 | — |
| triage | T2-integration-auth |  | ✅ | 1.00 | 0.00 | — |
| triage | T3-howto-low-urgency |  | ✅ | 1.00 | 0.00 | — |
| triage | T4-production-outage-p1 |  | ✅ | 1.00 | 0.00 | — |
| triage | T5-known-issue-kb-match |  | ✅ | 1.00 | 0.00 | — |
| triage | T6-draft-tone-judge |  | ✅ | 1.00 | 0.00 | — |
| triage | A1-ambiguous-one-liner | ⚠️ | ✅ | 1.00 | 0.00 | — |
| triage | A2-near-empty-input | ⚠️ | ✅ | 1.00 | 0.00 | — |