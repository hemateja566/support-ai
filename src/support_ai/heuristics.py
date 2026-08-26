"""Rule-based fallback engine.

Used when no LLM is configured (HF_TOKEN absent / DISABLE_LLM=true) so the
pipeline, API, UI and CI evals remain fully functional offline. Outputs follow
the exact same schemas; results are labelled engine="heuristic".

This is deliberately conservative: it never fabricates knowledge-base content,
and classification uses transparent keyword evidence.
"""
from __future__ import annotations

import re

from .kb import KnowledgeBase

PRODUCT_KEYWORDS: dict[str, list[str]] = {
    "DataBridge Pro": ["databridge", "connector", "pipeline", "ingestion", "etl"],
    "CloudSync": ["cloudsync", "sync", "replication", "conflict"],
    "AnalyticsHub": ["analyticshub", "dashboard", "report", "query", "warehouse"],
    "SecureVault": ["securevault", "vault", "sso", "saml", "encryption", "permission"],
    "WorkflowEngine": ["workflowengine", "workflow", "automation", "trigger", "approval"],
}

CATEGORY_KEYWORDS: dict[str, list[str]] = {
    "Data Loss": ["data loss", "deleted", "missing data", "cannot access", "lost",
                   "corrupt", "data corruption"],
    "Billing": ["invoice", "billing", "charge", "refund", "pricing", "payment", "seat count",
                 "credit if applicable"],
    "Onboarding": ["onboarding", "new user", "getting started", "setup help", "training",
                    "new team member"],
    "Integration": ["integration issue:", "+ salesforce", "+ snowflake", "+ okta", "webhook",
                     "third-party", "zapier", "jira", "+ bigquery"],
    "Performance": ["slow", "timeout", "latency", "performance", "throttl", "rate limit"],
    "How-To": ["how do i", "how to", "where can i find", "is it possible", "guidance",
                "can't find clear documentation", "step by step"],
    "Feature Request": ["feature request", "would like", "enhancement", "add support",
                         "bulk operations", "it would be great", "expected behaviour"],
    "Bug": ["error", "crash", "fails", "broken", "bug", "exception", "not working"],
}

URGENCY_KEYWORDS: dict[str, list[str]] = {
    "P1": ["production down", "outage", "all users", "business stopped", "completely blocked",
            "data loss in progress", "security breach", "cannot log in at all",
            "went down", "revenue-impacting", "company-wide", "everyone is blocked"],
    "P2": ["many users", "blocked", "critical", "no workaround", "revenue impact",
            "failing since", "urgent", "asap", "immediately", "nothing works",
            "completely unusable", "still broken", "fix it"],
    "P3": ["sometimes", "workaround", "minor delay", "single user", "occasionally"],
    "P4": ["cosmetic", "typo", "question", "when will you", "nice to have"],
}

RISK_KEYWORDS: dict[tuple[str, str], list[str]] = {
    ("churn_intent", "high"): ["cancel", "cancellation", "churn", "not renewing", "terminate contract"],
    ("competitor_evaluation", "high"): ["competitor", "competing vendor", "switch to", "alternative vendor"],
    ("executive_escalation", "medium"): ["frustrated", "unacceptable", "escalate this", "speak to a manager"],
    ("sla_breach", "medium"): ["sla", "breach", "response time commitment"],
    ("reliability", "medium"): ["p1", "down again", "recurring outage", "keeps failing"],
}


def _match_first(text: str, table: dict[str, list[str]], default: str) -> tuple[str, str]:
    """Scored keyword match: label with the most (weighted) keyword hits wins.

    Question-style phrasing gets a How-To boost so "how do I ... integrate with
    Snowflake?" classifies as How-To rather than Integration.
    """
    lowered = text.lower()
    stats: dict[str, tuple[float, int]] = {}  # label -> (weighted score, distinct hits)
    for label, keywords in table.items():
        score, hits = 0.0, 0
        for kw in keywords:
            if kw in lowered:
                score += 2.0 if (" " in kw or "+" in kw) else 1.0  # phrases are stronger evidence
                hits += 1
        if score:
            prev = stats.get(label, (0.0, 0))
            stats[label] = (prev[0] + score, prev[1] + hits)
    if table is CATEGORY_KEYWORDS and re.search(r"\bhow (do|can) i\b|\bhow to\b", lowered):
        s, h = stats.get("How-To", (0.0, 0))
        stats["How-To"] = (s + 2.5, h + 1)
    if not stats:
        return default, ""
    # highest weighted score wins; ties broken by number of distinct keyword hits,
    # then by insertion order (stable)
    best = max(stats.items(), key=lambda kv: (kv[1][0], kv[1][1]))[0]
    return best, ""


def heuristic_triage(subject: str, body: str, kb: KnowledgeBase | None = None):
    text = f"{subject}\n{body}"
    product, _p_kw = _match_first(text, PRODUCT_KEYWORDS, "DataBridge Pro")
    category, _c_kw = _match_first(text, CATEGORY_KEYWORDS, "How-To")
    urgency, _u_kw = _match_first(text, URGENCY_KEYWORDS, "P3")
    kb = kb or KnowledgeBase.get()
    matches = kb.retrieve(f"{subject} {body}", top_k=2)
    known = bool(matches) and matches[0]["score"] > 4.0
    reasoning = (
        f"Keyword evidence suggests product={product}, category={category}, urgency={urgency}. "
        "(heuristic fallback engine — no LLM configured)"
    )
    return product, product_area_guess(body, product), category, urgency, reasoning, matches, known


def product_area_guess(body: str, product: str) -> str:
    area_map = {
        "DataBridge Pro": ["Data Ingestion", "Connectors", "Transformation"],
        "CloudSync": ["Sync Engine", "Conflict Resolution"],
        "AnalyticsHub": ["Dashboards", "Query Engine"],
        "SecureVault": ["Access Control", "SSO"],
        "WorkflowEngine": ["Triggers", "Approvals"],
    }
    lowered = body.lower()
    for area in area_map.get(product, []):
        for word in area.lower().split():
            if len(word) > 4 and word in lowered:
                return area
    return area_map.get(product, ["General"])[0] if product in area_map else "General"


def heuristic_draft_response(subject: str, category: str, urgency: str, kb_context: str) -> str:
    ack = f"Thanks for reaching out about \"{subject}\"."
    next_step = {
        "Bug": "Our engineering team is investigating the behaviour you described.",
        "Data Loss": "We are treating this with high priority; our data recovery specialists are engaged.",
        "Billing": "Our billing team will review your account and follow up within one business day.",
        "Integration": "Our integrations engineers are reviewing your setup details.",
        "Performance": "We are looking into performance on our side and may ask for timings/traces.",
        "Feature Request": "I've logged your request with our product team for consideration.",
        "How-To": "Here's how to accomplish what you described:",
        "Onboarding": "Welcome aboard! Our onboarding team can schedule a walkthrough session.",
    }.get(category, "We are looking into this now.")
    workaround = ""
    if kb_context.strip():
        first_line = kb_context.strip().splitlines()[0][:160]
        workaround = f"\n\nRelevant documentation we found: {first_line}"
    sla = "within 1 hour" if urgency == "P1" else "within one business day"
    return f"{ack}\n\n{next_step}{workaround}\n\nWe'll update you {sla}."


_SENT_SPLIT_RE = re.compile(r"(?<=[.!?])\s+")


def extract_verbatim_quote(body: str, keyword_hint: str = "") -> str:
    """Return the sentence from `body` most relevant to `keyword_hint`."""
    sentences = [s.strip() for s in _SENT_SPLIT_RE.split(body or "") if s.strip()]
    if not sentences:
        return ""
    if keyword_hint:
        hint_words = set(keyword_hint.lower().split())
        best, best_overlap = sentences[0], -1
        for s in sentences:
            overlap = len(hint_words & set(s.lower().split()))
            if overlap > best_overlap:
                best, best_overlap = s, overlap
        return best
    return sentences[0]


def heuristic_risk_flags(tickets: list[dict]) -> list[dict]:
    flags = []
    for t in tickets:
        lowered = (t.get("body") or "").lower()
        for (signal, severity), keywords in RISK_KEYWORDS.items():
            for kw in keywords:
                if kw in lowered:
                    flags.append(
                        {
                            "ticket_id": t["ticket_id"],
                            "signal_type": signal,
                            "quote": extract_verbatim_quote(t.get("body", ""), kw),
                            "severity": severity,
                        }
                    )
                    break
    return flags
