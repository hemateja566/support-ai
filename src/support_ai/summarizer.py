"""Task 2 — TAM account health summariser (deterministic).

Design for determinism:
- All statistics are computed in pure Python (no model involvement).
- LLM calls use temperature=0 and a fixed seed.
- The final brief is assembled from a fixed template, so identical input
  always produces byte-identical output (verified by evals).
"""
from __future__ import annotations

import hashlib
import json
import logging
from datetime import datetime, timezone

from .config import SETTINGS, dataset_reference_time
from .heuristics import heuristic_risk_flags
from .kb import KnowledgeBase
from .llm import LLMUnavailableError, extract_json, get_client
from .prompts import registry as prompts
from .schemas import AccountBrief, AccountStats, RiskFlag

log = logging.getLogger(__name__)

_UNRESOLVED = {"Open", "In Progress", "Pending Customer"}


# ------------------------------------------------------------------ data access
def load_accounts() -> list[dict]:
    from .config import DATA_DIR

    return json.loads((DATA_DIR / "accounts.json").read_text(encoding="utf-8"))


def load_tickets() -> list[dict]:
    from .config import DATA_DIR

    return json.loads((DATA_DIR / "tickets.json").read_text(encoding="utf-8"))


def _parse_ts(ts: str) -> datetime:
    return datetime.fromisoformat(ts.replace("Z", "+00:00"))


def tickets_for_account(account_id: str, tickets: list[dict], days: int = 90,
                        reference: datetime | None = None) -> list[dict]:
    ref = reference or _parse_ts(dataset_reference_time())
    cutoff = ref.timestamp() - days * 86400
    out = []
    for t in tickets:
        if t.get("account_id") != account_id:
            continue
        created = _parse_ts(t["created_at"]).timestamp()
        if created >= cutoff and created <= ref.timestamp() + 86400:
            out.append(t)
    out.sort(key=lambda t: t["created_at"])
    return out


def compute_stats(account: dict, tickets_90d: list[dict], reference: datetime) -> AccountStats:
    cats = [t.get("category") for t in tickets_90d]
    top_category = max(set(cats), key=cats.count) if cats else "n/a"
    seats_l = account.get("seats_licensed")
    seats_a = account.get("seats_active")
    utilisation = round(seats_a / seats_l, 3) if seats_l else None
    renewal = account.get("renewal_date")
    qbr = account.get("last_qbr_date")

    def days_between(date_str: str | None, end: datetime) -> int | None:
        if not date_str:
            return None
        d = datetime.fromisoformat(date_str).replace(tzinfo=timezone.utc)
        return (end - d).days

    return AccountStats(
        account_id=account["account_id"],
        company=account.get("company", "Unknown"),
        plan_tier=account.get("plan_tier", "Unknown"),
        tam=account.get("tam", "Unassigned"),
        arr_usd=account.get("arr_usd"),
        seats_licensed=seats_l,
        seats_active=seats_a,
        seat_utilisation=utilisation,
        health_status=account.get("health_status", "Unknown"),
        usage_trend=account.get("usage_trend", "Unknown"),
        nps_score=account.get("nps_score"),
        open_tickets_90d=len(tickets_90d),
        p1_count_90d=sum(1 for t in tickets_90d if t.get("urgency") == "P1"),
        unresolved_count=sum(1 for t in tickets_90d if t.get("status") in _UNRESOLVED),
        top_category=top_category,
        days_since_last_qbr=days_between(qbr, reference),
        days_to_renewal=(
            -days_between(renewal, reference) if renewal else None
        ),
    )


# ------------------------------------------------------- deterministic assembly
def brief_hash(brief_core: dict) -> str:
    payload = json.dumps(brief_core, sort_keys=True)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]


def build_facts_block(stats: AccountStats, account: dict, flags: list[RiskFlag]) -> str:
    lines = [
        f"Company: {stats.company} ({stats.plan_tier} plan, ${stats.arr_usd:,} ARR)" if stats.arr_usd else f"Company: {stats.company} ({stats.plan_tier} plan)",
        f"Health: {stats.health_status} | Usage trend: {stats.usage_trend} | NPS: {stats.nps_score if stats.nps_score is not None else 'n/a'}",
        f"Seat utilisation: {stats.seats_active}/{stats.seats_licensed} active ({stats.seat_utilisation:.0%})" if stats.seat_utilisation is not None else "Seats: unknown",
        f"Tickets last 90d: {stats.open_tickets_90d} total, {stats.p1_count_90d} P1, {stats.unresolved_count} unresolved; most common category: {stats.top_category}",
        f"Days since last QBR: {stats.days_since_last_qbr}" if stats.days_since_last_qbr is not None else "No QBR on record",
        f"Days to renewal: {stats.days_to_renewal}" if stats.days_to_renewal is not None else "Renewal date: unknown",
    ]
    notes = account.get("escalation_notes") or []
    if notes:
        lines.append("Account escalation notes: " + " | ".join(notes))
    if flags:
        lines.append(f"{len(flags)} risk flag(s) detected in ticket history")
    return "\n".join(lines)


def generate_account_brief(account_id: str) -> AccountBrief:
    """Main entry point: account_id -> deterministic AccountBrief."""
    accounts = load_accounts()
    account = next((a for a in accounts if a["account_id"] == account_id), None)
    tickets_all = load_tickets()

    reference = _parse_ts(dataset_reference_time())
    generated_at = reference.isoformat().replace("+00:00", "Z")  # fixed to dataset clock
    tickets_90d = tickets_for_account(account_id, tickets_all, days=90, reference=reference)

    # Missing-account handling is graceful by design (data gaps are intentional).
    if account is None:
        account = {
            "account_id": account_id, "company": f"(unknown — no record for {account_id})",
            "plan_tier": "Unknown", "tam": "Unassigned",
        }

    stats = compute_stats(account, tickets_90d, reference)

    client = get_client()
    engine = "llm"
    try:
        # --- step 1: risk flag detection over ticket history ------------------
        tickets_blob = "\n\n".join(
            f"ticket_id={t['ticket_id']} urgency={t['urgency']} status={t['status']}\n"
            f"subject: {t['subject']}\nbody: {t['body']}"
            for t in tickets_90d[-25:]  # cap context window
        ) or "(no tickets in window)"
        risk_prompt = prompts.RISK_FLAGS.render(tickets=tickets_blob)
        risk_raw = client.complete(
            [{"role": "user", "content": risk_prompt}],
            temperature=SETTINGS.temperature_summarise,
            max_tokens=700,
            seed=SETTINGS.seed,
            cache_key_extra=f"risk:{prompts.RISK_FLAGS.version}:{account_id}",
        ).content
        llm_flags = _normalise_flags(extract_json_array(risk_raw), tickets_90d)

    except (LLMUnavailableError, ValueError) as err:
        if not SETTINGS.allow_llm_fallback_heuristics:
            raise
        log.warning("Brief falling back to heuristic engine: %s", err)
        engine = "heuristic"
        llm_flags = [RiskFlag(**f) for f in heuristic_risk_flags(tickets_90d)]

    # --- deterministic signal augmentation (always runs) ----------------------
    det_flags = deterministic_account_note_flags(account)
    all_flags = merge_flags(llm_flags, det_flags)

    # --- step 2+3: exec summary & talking points ------------------------------
    facts = build_facts_block(stats, account, all_flags)
    kb_ctx = KnowledgeBase.get().context_block(
        " ".join(t.get("subject", "") for t in tickets_90d[:10]) + " " + stats.top_category,
        top_k=2,
    )
    risks_blob = "\n".join(f"- [{f.signal_type}/{f.severity}] {f.ticket_id}: {f.quote}" for f in all_flags) or "(none)"

    try:
        if engine == "llm":
            summary_text = client.complete(
                [{"role": "user", "content": prompts.EXEC_SUMMARY.render(facts=facts)}],
                temperature=SETTINGS.temperature_summarise,
                max_tokens=300,
                seed=SETTINGS.seed,
                cache_key_extra=f"exec:{prompts.EXEC_SUMMARY.version}:{account_id}",
            ).content.strip()
            talking_text = client.complete(
                [{"role": "user", "content": prompts.TALKING_POINTS.render(facts=facts, risks=risks_blob, kb_context=kb_ctx or "(none)")}],
                temperature=SETTINGS.temperature_summarise,
                max_tokens=400,
                seed=SETTINGS.seed,
                cache_key_extra=f"talk:{prompts.TALKING_POINTS.version}:{account_id}",
            ).content.strip()
            talking_points = [
                ln.lstrip("-•* ").strip() for ln in talking_text.splitlines() if ln.strip().startswith(("-", "•", "*"))
            ]
            if not talking_points:  # model ignored bullet instruction
                talking_points = [ln.strip() for ln in talking_text.splitlines() if ln.strip()]
        else:
            raise LLMUnavailableError("engine==heuristic short-circuit")
    except LLMUnavailableError:
        if engine == "llm":
            log.warning("Summary stage fell back to heuristics")
            engine = "heuristic"
        summary_text, talking_points = heuristic_summary_sections(stats, all_flags)

    core = {
        "account_id": account_id,
        "stats": stats.model_dump(),
        "executive_summary": summary_text,
        "open_risks": [f.model_dump() for f in all_flags],
        "talking_points": talking_points,
    }
    brief = AccountBrief(
        account_id=account_id,
        generated_at=generated_at,
        reference_time=dataset_reference_time(),
        stats=stats,
        executive_summary=summary_text,
        open_risks=all_flags,
        talking_points=talking_points,
        prompt_versions={
            p.name: p.version
            for p in (prompts.RISK_FLAGS, prompts.EXEC_SUMMARY, prompts.TALKING_POINTS)
        },
        engine=engine,  # type: ignore[arg-type]
        deterministic_rerun_hash=brief_hash(core),
    )
    return brief


# --------------------------------------------------------------------- helpers
def extract_json_array(text: str) -> list[dict]:
    import re

    fence = re.search(r"```(?:json)?\s*(.*?)\s*```", text, re.DOTALL)
    candidates = [fence.group(1)] if fence else []
    start = text.find("[")
    while start != -1:
        candidates.append(text[start:])
        start = text.find("[", start + 1)
    candidates.append(text)
    for cand in candidates:
        try:
            parsed = json.loads(cand)
            if isinstance(parsed, list):
                return parsed
        except json.JSONDecodeError:
            continue
    return []


def _normalise_flags(raw: list[dict], tickets_90d: list[dict]) -> list[RiskFlag]:
    bodies = {t["ticket_id"]: t.get("body", "") for t in tickets_90d}
    flags: list[RiskFlag] = []
    seen_ids: set[str] = set()
    for item in raw:
        tid = str(item.get("ticket_id", "")).strip()
        quote = str(item.get("quote", "")).strip()
        if tid not in bodies or tid in seen_ids or not quote:
            continue
        seen_ids.add(tid)
        # Enforce verbatim quotes: repair partial/paraphrased quotes when possible.
        if quote not in bodies[tid]:
            repaired = _repair_quote(quote, bodies[tid])
            if repaired is None:
                continue  # drop fabricated quotes rather than ship them
            quote = repaired
        severity = str(item.get("severity", "medium")).lower()
        flags.append(
            RiskFlag(
                ticket_id=tid,
                signal_type=str(item.get("signal_type", "reliability")),
                quote=quote,
                severity="high" if severity == "high" else "medium",
            )
        )
    return flags


def _repair_quote(quote: str, body: str) -> str | None:
    """Find the best verbatim sentence matching a paraphrased model quote."""
    from .heuristics import extract_verbatim_quote

    candidate = extract_verbatim_quote(body, quote[:60])
    overlap = len(set(candidate.lower().split()) & set(quote.lower().split()))
    if overlap >= max(3, int(0.5 * len(set(quote.lower().split())))):
        return candidate
    return None


def deterministic_account_note_flags(account: dict) -> list[RiskFlag]:
    """Convert escalation_notes into flags with verbatim quotes (pure code path)."""
    mapping = {
        "vendor evaluation": ("competitor_evaluation", "high"),
        "competing vendor": ("competitor_evaluation", "high"),
        "cancel": ("churn_intent", "high"),
        "churn": ("churn_intent", "high"),
        "frustrat": ("executive_escalation", "medium"),
        "escalat": ("executive_escalation", "medium"),
        "p1": ("reliability", "medium"),
        "outage": ("reliability", "medium"),
    }
    flags: list[RiskFlag] = []
    for note in account.get("escalation_notes") or []:
        lowered = note.lower()
        matched = False
        for needle, (signal, sev) in mapping.items():
            if needle in lowered:
                flags.append(
                    RiskFlag(
                        ticket_id="ACCOUNT-NOTE",
                        signal_type=signal,
                        quote=note,
                        severity=sev,  # type: ignore[arg-type]
                        source="account_notes",
                    )
                )
                matched = True
                break
        if not matched:
            flags.append(
                RiskFlag(
                    ticket_id="ACCOUNT-NOTE", signal_type="other", quote=note,
                    severity="medium", source="account_notes",
                )
            )
    return flags


def merge_flags(a: list[RiskFlag], b: list[RiskFlag]) -> list[RiskFlag]:
    merged: list[RiskFlag] = list(a)
    existing_quotes = {f.quote for f in merged}
    for flag in b:
        if flag.quote not in existing_quotes:
            merged.append(flag)
    order = {"high": 0, "medium": 1}
    merged.sort(key=lambda f: order[f.severity])
    return merged


def heuristic_summary_sections(stats: AccountStats, flags: list[RiskFlag]):
    high = sum(1 for f in flags if f.severity == "high")
    sentences = [
        f"{stats.company} is on the {stats.plan_tier} plan with health status '{stats.health_status}' "
        f"and a '{stats.usage_trend}' usage trend.",
        f"Over the last 90 days the account filed {stats.open_tickets_90d} tickets "
        f"({stats.p1_count_90d} P1, {stats.unresolved_count} still unresolved), most commonly '{stats.top_category}'.",
        (
            f"{len(flags)} risk signal(s) detected, {high} of them high severity."
            if flags else "No churn or escalation signals were detected in the current window."
        ),
        f"Renewal is in ~{stats.days_to_renewal} days and the last QBR was {stats.days_since_last_qbr} days ago."
        if stats.days_to_renewal is not None and stats.days_since_last_qbr is not None
        else "Renewal/QBR dates are incomplete on this account record.",
    ]
    points = [
        "Review unresolved P1/P2 tickets and confirm remediation timelines",
        "Address each flagged risk signal explicitly with next steps",
        "Confirm seat-utilisation plans before renewal",
        "Schedule the overdue QBR" if (stats.days_since_last_qbr or 0) > 120 else "Recap QBR action items",
    ]
    return " ".join(sentences), points
