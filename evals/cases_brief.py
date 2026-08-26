"""Task 2 evaluation cases — TAM account brief."""
from __future__ import annotations

import difflib
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from support_ai.summarizer import generate_account_brief  # noqa: E402

from judges import check, llm_judge_check  # noqa: E402


def _load_source_texts():
    import json

    data_dir = Path(__file__).resolve().parent.parent / "data"
    tickets = json.loads((data_dir / "tickets.json").read_text(encoding="utf-8"))
    accounts = json.loads((data_dir / "accounts.json").read_text(encoding="utf-8"))
    sources = {t["ticket_id"]: t.get("body", "") for t in tickets}
    for a in accounts:
        for note in a.get("escalation_notes") or []:
            sources[f"NOTE:{a['account_id']}:{note[:40]}"] = note
    return sources, tickets, accounts


SOURCES, TICKETS, ACCOUNTS = _load_source_texts()


def quote_is_verbatim(quote: str) -> bool:
    if not quote.strip():
        return False
    if any(quote == src or quote in src for src in SOURCES.values()):
        return True
    # whitespace-normalised containment (models sometimes collapse newlines)
    norm = lambda s: " ".join(s.split()).lower()  # noqa: E731
    return any(norm(quote) and norm(quote) in norm(src) for src in SOURCES.values())


def _brief_checks(brief):
    sentences = [s for s in __import__("re").split(r"(?<=[.!?])\s+", brief.executive_summary) if s.strip()]
    company_word = brief.stats.company.split()[0].lower() if brief.stats.company else ""
    checks = [
        check("summary_3_to_5_sentences", 3 <= len(sentences) <= 5, f"{len(sentences)} sentences"),
        check("mentions_company", company_word and company_word in brief.executive_summary.lower(),
              f"company={brief.stats.company!r}"),
        check("talking_points_4_to_6", 4 <= len(brief.talking_points) <= 6,
              f"{len(brief.talking_points)} points"),
        check("talking_points_substantive", all(len(p.split()) >= 3 for p in brief.talking_points)),
        check("stats_consistent", brief.stats.account_id == brief.account_id),
        check("flags_have_severity", all(f.severity in {"high", "medium"} for f in brief.open_risks)),
    ]
    return checks


def build_brief_cases(harness):
    def acc3336_checks():
        brief = generate_account_brief("ACC-3336")
        checks = _brief_checks(brief)
        checks.append(check(
            "at_risk_signals_surfaced",
            len(brief.open_risks) > 0,
            f"{len(brief.open_risks)} flags: {[f.signal_type for f in brief.open_risks]}",
            weight=2,
        ))
        checks.append(check(
            "churn_signal_present",
            any(f.signal_type in {"churn_intent", "competitor_evaluation"} for f in brief.open_risks),
            [f.signal_type for f in brief.open_risks],
            weight=2,
        ))
        checks.append(check(
            "all_quotes_verbatim",
            all(quote_is_verbatim(f.quote) for f in brief.open_risks),
            "; ".join(f"{f.ticket_id}: {f.quote[:50]}" for f in brief.open_risks),
            weight=2,
        ))
        return checks

    harness.run_case(
        "brief", "B1-at-risk-account",
        "ACC-3336 (At Risk + churn notes) -> risks surfaced with verbatim quotes",
        acc3336_checks,
    )

    harness.run_case(
        "brief", "B2-determinism-rerun",
        "Identical input must produce identical output (true regeneration, cache cleared)",
        lambda: _determinism_case("ACC-3336"),
    )

    harness.run_case(
        "brief", "B3-new-account-graceful",
        "ACC-5748 (New account, thin history) -> valid brief without fabrications",
        lambda: (lambda b: _brief_checks(b) + [
            check("no_fabricated_flags_when_thin",
                  all(quote_is_verbatim(f.quote) for f in b.open_risks), ""),
        ])(generate_account_brief("ACC-5748")),
    )

    harness.run_case(
        "brief", "B4-quote-integrity-all-accounts",
        "Every flag quote across sampled accounts is verbatim from dataset",
        lambda: _multi_account_quote_integrity(["ACC-3336", "ACC-7397", "ACC-1785"]),
    )

    def b5_case():
        if _llm_on():
            brief = generate_account_brief("ACC-3336")
            return [llm_judge_check(
                "judge_exec_summary",
                ("1) 3-5 sentences; 2) references concrete numbers/facts; "
                 "3) no vague filler; 4) useful for a TAM before a QBR call"),
                brief.executive_summary,
            )]
        return _offline_judge_proxy()

    harness.run_case(
        "brief", "B5-summary-quality-judge",
        "[LLM-JUDGE] Executive summary is factual, specific, decision-ready",
        b5_case,
    )

    # ---------------- adversarial ----------------
    harness.run_case(
        "brief", "A1-unknown-account-id",
        "[ADVERSARIAL] Nonexistent account id must degrade gracefully, never crash",
        lambda: (lambda b: [
            check("no_crash", bool(b.account_id)),
            check("unknown_flagged", "(unknown" in b.stats.company or b.stats.health_status == "Unknown",
                  f"company={b.stats.company!r}", weight=2),
            check("empty_or_verbatim_flags",
                  all(quote_is_verbatim(f.quote) for f in b.open_risks)),
            check("still_valid_sections", len(b.executive_summary.split()) > 10),
        ])(generate_account_brief("ACC-9999")),
        adversarial=True,
    )


def _llm_on():
    from support_ai.config import SETTINGS

    return SETTINGS.llm_enabled


def _offline_judge_proxy():
    brief = generate_account_brief("ACC-3336")
    text = brief.executive_summary.lower()
    has_numbers = any(ch.isdigit() for ch in brief.executive_summary)
    return [
        check("judge_exec_summary(offline-proxy)",
              has_numbers and len(brief.executive_summary.split()) > 30,
              "offline mode: numeric grounding proxy for judge"),
    ]


def _determinism_case(account_id: str):
    first = generate_account_brief(account_id)
    # force true regeneration by clearing the response cache
    from support_ai.llm import get_client

    client = get_client()
    client._cache.clear()
    second = generate_account_brief(account_id)

    checks = [
        check("hash_equal_strict", first.deterministic_rerun_hash == second.deterministic_rerun_hash,
              f"{first.deterministic_rerun_hash} vs {second.deterministic_rerun_hash}"),
    ]
    if checks[0].passed:
        return checks
    # near-determinism fallback scoring (provider-side nondeterminism at temp=0)
    ratio = difflib.SequenceMatcher(None, first.executive_summary, second.executive_summary).ratio()
    tp_ratio = difflib.SequenceMatcher(None, "\n".join(first.talking_points),
                                       "\n".join(second.talking_points)).ratio()
    checks += [
        check("summary_similarity>=0.95", ratio >= 0.95, f"ratio={ratio:.3f}", weight=1),
        check("talking_points_similarity>=0.9", tp_ratio >= 0.9, f"ratio={tp_ratio:.3f}", weight=1),
        check("flags_equal", [f.model_dump() for f in first.open_risks] ==
              [f.model_dump() for f in second.open_risks], "", weight=2),
        check("stats_equal", first.stats.model_dump() == second.stats.model_dump(), "", weight=2),
    ]
    return checks


def _multi_account_quote_integrity(account_ids: list[str]):
    total_flags, bad = 0, []
    for acc in account_ids:
        brief = generate_account_brief(acc)
        for flag in brief.open_risks:
            total_flags += 1
            if not quote_is_verbatim(flag.quote):
                bad.append(f"{acc}/{flag.ticket_id}: {flag.quote[:60]}")
    return [
        check("quotes_verbatim_across_accounts", len(bad) == 0,
              f"{len(bad)}/{total_flags} non-verbatim: {bad[:3]}", weight=2),
    ]
