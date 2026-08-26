"""Offline unit tests — no network required. Run: pytest tests/ -q"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from support_ai.heuristics import extract_verbatim_quote, heuristic_triage  # noqa: E402
from support_ai.kb import KnowledgeBase  # noqa: E402
from support_ai.schemas import TriageResult  # noqa: E402
from support_ai.summarizer import (  # noqa: E402
    compute_stats,
    tickets_for_account,
    _parse_ts,
)


def test_kb_retrieval_returns_relevant_doc():
    kb = KnowledgeBase.get()
    hits = kb.retrieve("SSO SAML authentication not working", top_k=3)
    assert hits, "expected at least one hit"
    joined = " ".join(h["path"] for h in hits)
    assert "authentication" in joined or "sso" in joined.lower(), f"got {joined}"


def test_bm25_deterministic():
    kb = KnowledgeBase.get()
    a = kb.retrieve("connector timeout pipeline failing", top_k=5)
    b = kb.retrieve("connector timeout pipeline failing", top_k=5)
    assert [h["doc_id"] for h in a] == [h["doc_id"] for h in b]


def test_verbatim_quote_extraction():
    body = ("Our production went down yesterday. Everyone is blocked and we are losing money. "
            "Please help immediately.")
    q = extract_verbatim_quote(body, "blocked")
    assert q == "Everyone is blocked and we are losing money."


def test_tickets_90d_window_uses_dataset_clock():
    tickets = json.loads((ROOT / "data" / "tickets.json").read_text(encoding="utf-8"))
    ref = _parse_ts(max(t["created_at"] for t in tickets))
    got = tickets_for_account("ACC-3336", tickets, days=90, reference=ref)
    ids = {t["account_id"] for t in got}
    assert ids <= {"ACC-3336"}


def test_compute_stats_counts_p1_and_unresolved():
    account = {"account_id": "X", "company": "X", "seats_licensed": 10, "seats_active": 5}
    tickets = [
        {"urgency": "P1", "status": "Open", "category": "Bug"},
        {"urgency": "P2", "status": "Closed", "category": "Bug"},
        {"urgency": "P3", "status": "In Progress", "category": "How-To"},
    ]
    from datetime import datetime, timezone

    stats = compute_stats(account, tickets, datetime.now(timezone.utc))
    assert stats.p1_count_90d == 1
    assert stats.unresolved_count == 2
    assert stats.seat_utilisation == 0.5


def test_heuristic_triage_schema_valid():
    product, area, category, urgency, reasoning, matches, known = heuristic_triage(
        "Production down!", "All users blocked, revenue impacting outage right now."
    )
    assert urgency in {"P1", "P2", "P3", "P4"}
    assert category in {"Bug", "Feature Request", "How-To", "Performance",
                        "Billing", "Integration", "Onboarding", "Data Loss"}
    assert len(reasoning) > 0


def test_triage_result_model_roundtrip():
    r = TriageResult(product="CloudSync", category="Bug", urgency="P2",
                     reasoning="x" * 40, recommended_team="Tier-1 Support",
                     draft_first_response="Thanks for reaching out, we are investigating.")
    parsed = TriageResult.model_validate_json(r.model_dump_json())
    assert parsed.product == "CloudSync"
