"""Task 1 — Intelligent ticket triage agent.

Pipeline: classify (LLM, structured JSON) -> KB retrieval (local BM25) ->
responder routing (rule table) -> draft first response (LLM).

Public API:
    triage_ticket(subject, body, ticket_id=None) -> TriageResult
"""
from __future__ import annotations

import logging
import time

from .config import SETTINGS
from .heuristics import heuristic_draft_response, heuristic_triage
from .kb import KnowledgeBase
from .llm import LLMUnavailableError, extract_json, get_client
from .prompts.registry import TRIAGE_CLASSIFY, TRIAGE_RESPONSE
from .schemas import TEAM_ROUTING, TriageResult

log = logging.getLogger(__name__)


def _route_team(category: str, urgency: str) -> str:
    team = TEAM_ROUTING.get(category, "Tier-1 Support")
    if urgency == "P1":
        team = f"{team} + Incident Response"
    return team


def triage_ticket(
    subject: str,
    body: str,
    ticket_id: str | None = None,
) -> TriageResult:
    """Classify and triage a raw support ticket. See module docstring."""
    started = time.perf_counter()
    kb = KnowledgeBase.get()
    client = get_client()

    engine = "llm"
    try:
        classify_prompt = TRIAGE_CLASSIFY.render(subject=subject, body=body)
        resp = client.complete(
            [{"role": "user", "content": classify_prompt}],
            temperature=SETTINGS.temperature_classify,
            max_tokens=400,
            seed=SETTINGS.seed,
            cache_key_extra=f"triage-classify:{TRIAGE_CLASSIFY.version}",
        )
        parsed = extract_json(resp.content)
        product = str(parsed.get("product", "")).strip()
        product_area = str(parsed.get("product_area", "")).strip()
        category = str(parsed.get("category", "")).strip()
        urgency = str(parsed.get("urgency", "")).strip().upper()
        reasoning = str(parsed.get("reasoning", "")).strip()
        if not (product and category and urgency):
            raise ValueError(f"incomplete classification payload: {parsed}")

        # Retrieval always runs locally (deterministic), seeded by the ticket text.
        kb_matches = kb.retrieve(f"{subject} {product} {product_area} {category} {body}", top_k=3)
        known_issue = bool(kb_matches) and kb_matches[0]["score"] >= 4.0

        draft_prompt = TRIAGE_RESPONSE.render(
            subject=subject,
            body=body[:1500],
            kb_context=kb.context_block(f"{subject} {body}", top_k=2) or "(none)",
        )
        draft = client.complete(
            [{"role": "user", "content": draft_prompt}],
            temperature=SETTINGS.temperature_classify,
            max_tokens=350,
            seed=SETTINGS.seed,
            cache_key_extra=f"triage-draft:{TRIAGE_RESPONSE.version}",
        ).content.strip()

    except (LLMUnavailableError, ValueError) as err:
        if not SETTINGS.allow_llm_fallback_heuristics:
            raise
        log.warning("Falling back to heuristic engine: %s", err)
        engine = "heuristic"
        product, product_area, category, urgency, reasoning, matches, known = heuristic_triage(
            subject, body, kb
        )
        kb_matches = matches
        known_issue = known
        draft = heuristic_draft_response(
            subject, category, urgency, kb.context_block(f"{subject} {body}", top_k=2)
        )

    result = TriageResult(
        ticket_id=ticket_id,
        product=product,
        product_area=product_area,
        category=category,
        urgency=urgency,
        reasoning=reasoning,
        known_issue_match=known_issue,
        kb_matches=kb_matches,
        recommended_team=_route_team(str(category), str(urgency)),
        draft_first_response=draft,
        prompt_versions={
            TRIAGE_CLASSIFY.name: TRIAGE_CLASSIFY.version,
            TRIAGE_RESPONSE.name: TRIAGE_RESPONSE.version,
        },
        engine=engine,
        latency_s=round(time.perf_counter() - started, 3),
    )
    return result
