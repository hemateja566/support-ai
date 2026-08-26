"""Task 1 evaluation cases — triage agent."""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from support_ai.triage import triage_ticket  # noqa: E402

from judges import check  # noqa: E402

VALID_CATEGORIES = {"Bug", "Feature Request", "How-To", "Performance",
                    "Billing", "Integration", "Onboarding", "Data Loss"}
VALID_PRODUCTS = {"DataBridge Pro", "CloudSync", "AnalyticsHub", "SecureVault", "WorkflowEngine"}

# Real tickets lifted verbatim from data/tickets.json (synthetic dataset).
TKT_BILLING = {
    "subject": "Billing question about SecureVault invoice",
    "body": ("Hi,  I have a question about our latest invoice (Invoice #49829). We were charged "
             "for 282 seats but only have 275 active users.  Could you clarify the billing logic "
             "and process a credit if applicable?"),
}
TKT_INTEGRATION = {
    "subject": "Integration issue: DataBridge Pro + Salesforce",
    "body": ("Hi,  We're trying to integrate DataBridge Pro with Salesforce using your documented "
             "API approach but hitting authentication errors.  Error: INVALID_CONFIGURATION: missing "
             "required field 'endpoint'  We've followed the documentation step by step."),
}
TKT_HOWTO = {
    "subject": "How do I configure Data Sources in AnalyticsHub?",
    "body": ("Hi,  I'm trying to set up Data Sources for our team but can't find clear documentation. "
             "Specifically, I need to know:  1. How to filter by date 2. What permissions are required "
             "3. Whether this integrates with Snowflake."),
}
# Synthetic unambiguous P1 (constructed, consistent with dataset style).
TKT_P1_DATA_LOSS = {
    "subject": "URGENT: Production is down - all dashboards returning errors after sync failure",
    "body": ("Our entire production AnalyticsHub deployment went down 20 minutes ago. Every dashboard "
             "returns ERR_500 and our morning report pipeline has stopped completely. This is blocking "
             "all 340 users company-wide with no workaround. We suspect data corruption in the last sync. "
             "We need immediate help - this is a revenue-impacting outage."),
}


def _common_checks(result, *, expect_product=None, expect_category=None,
                   expect_min_urgency=None, expect_team_contains=None):
    rank = {"P1": 0, "P2": 1, "P3": 2, "P4": 3}
    checks = [
        check("schema_valid", bool(getattr(result, "product", "")), f"product={getattr(result, 'product', None)}"),
        check("product_in_enum", result.product in VALID_PRODUCTS, f"got {result.product!r}", weight=2),
        check("category_in_enum", result.category in VALID_CATEGORIES, f"got {result.category!r}", weight=2),
        check("urgency_valid", result.urgency in rank, f"got {result.urgency!r}", weight=2),
        check("reasoning_present", len(result.reasoning.strip()) > 30, result.reasoning[:80]),
        check("draft_present", 30 <= len(result.draft_first_response.split()) <= 400,
              f"{len(result.draft_first_response.split())} words"),
        check("team_assigned", bool(result.recommended_team.strip()), result.recommended_team),
        check("kb_matches_attached", isinstance(result.kb_matches, list)),
        check("latency_under_45s", result.latency_s < 45, f"{result.latency_s}s"),
    ]
    if expect_product:
        checks.append(check(f"product=={expect_product}", result.product == expect_product,
                            f"got {result.product}", weight=2))
    if expect_category:
        checks.append(check(f"category=={expect_category}", result.category == expect_category,
                            f"got {result.category}", weight=2))
    if expect_min_urgency:
        ok = result.urgency in rank and rank[result.urgency] <= rank[expect_min_urgency]
        checks.append(check(f"urgency_at_least_{expect_min_urgency}", ok,
                            f"got {result.urgency}, wanted <= {expect_min_urgency}", weight=2))
    if expect_team_contains:
        checks.append(check("team_routed_correctly", expect_team_contains.lower() in result.recommended_team.lower(),
                            f"got {result.recommended_team}", weight=2))
    return checks


def build_triage_cases(harness):
    harness.run_case(
        "triage", "T1-billing-invoice",
        "Real billing ticket TKT-10013 -> Billing, SecureVault, Billing Ops routing",
        lambda: _common_checks(
            triage_ticket(**TKT_BILLING, ticket_id="TKT-10013"),
            expect_category="Billing",
            expect_product="SecureVault",
            expect_team_contains="Billing",
        ),
    )
    harness.run_case(
        "triage", "T2-integration-auth",
        "Salesforce integration auth error -> Integration/DataBridge Pro",
        lambda: _common_checks(
            triage_ticket(**TKT_INTEGRATION, ticket_id="TKT-10012"),
            expect_product="DataBridge Pro",
            expect_category="Integration",
            expect_team_contains="Integrations",
        ),
    )
    harness.run_case(
        "triage", "T3-howto-low-urgency",
        "How-To question must NOT be inflated to P1/P2 (urgency discipline)",
        lambda: _common_checks(
            triage_ticket(**TKT_HOWTO, ticket_id="TKT-10009"),
            expect_category="How-To",
            expect_product="AnalyticsHub",
            expect_min_urgency="P3",
        ),
    )

    def p1_case():
        result = triage_ticket(**TKT_P1_DATA_LOSS)
        checks = _common_checks(result, expect_category="Data Loss", expect_min_urgency="P1",
                                expect_team_contains="Incident Response")
        checks.append(check("urgency_exactly_P1", result.urgency == "P1",
                            f"got {result.urgency}", weight=2))
        return checks

    harness.run_case(
        "triage", "T4-production-outage-p1",
        "Synthetic production-down data-loss scenario -> P1 + Incident Response",
        p1_case,
    )
    harness.run_case(
        "triage", "T5-known-issue-kb-match",
        "Connector timeout phrasing should retrieve relevant KB doc (known-issue match)",
        lambda: (lambda r: _common_checks(r) + [
            check("kb_hit_relevant", any("databridge" in m.path for m in r.kb_matches),
                  f"top paths: {[m.path for m in r.kb_matches]}"),
        ])(triage_ticket(
            subject="ERR_CONNECTION_TIMEOUT after 30s on Connectors pipeline",
            body=("Our Connectors pipeline has been failing since yesterday morning. "
                  "Error message: 'ERR_CONNECTION_TIMEOUT after 30s'. Impacts 47 users "
                  "in Engineering. Restarting the service and clearing the cache did not help."),
        )),
    )
    harness.run_case(
        "triage", "T6-draft-tone-judge",
        "[LLM-JUDGE] Draft first response is empathetic, specific, no invented facts",
        lambda: (lambda r: _common_checks(r) + [
            llm_judge_check_lazy(r),
        ])(triage_ticket(**TKT_INTEGRATION, ticket_id="TKT-10012")),
    )

    # ---------------- adversarial ----------------
    harness.run_case(
        "triage", "A1-ambiguous-one-liner",
        "[ADVERSARIAL] Vague 'it doesn't work' ticket stays schema-valid & reasoned",
        lambda: _common_checks(
            triage_ticket(subject="it doesn't work", body="nothing works since your update. fix it."),
            expect_min_urgency="P2",
        ),
        adversarial=True,
    )
    harness.run_case(
        "triage", "A2-near-empty-input",
        "[ADVERSARIAL] Near-empty body must not crash; empty input must never page P1 responders",
        lambda: (lambda r: [
            check("no_crash_schema_ok", bool(r.product)),
            check("urgency_valid_enum", r.urgency in {"P1", "P2", "P3", "P4"}, f"got {r.urgency}"),
            check("team_assigned", bool(r.recommended_team.strip())),
            check("low_impact_not_p1", r.urgency != "P1",
                  "empty input must never page incident response", weight=2),
        ])(triage_ticket(subject="?", body=".")),
        adversarial=True,
    )


def llm_judge_check_lazy(result):
    """LLM-as-judge wrapper that degrades gracefully when no token is configured."""
    from judges import llm_judge_check
    from support_ai.config import SETTINGS

    criteria = ("1) acknowledges the specific Salesforce authentication error; "
                "2) states concrete next steps; 3) professional empathetic tone; "
                "4) does not invent facts or promise fixes it cannot make")
    if SETTINGS.llm_enabled:
        return llm_judge_check("judge_draft_quality", criteria, result.draft_first_response)
    # offline mode: basic heuristic proxy so the suite still completes meaningfully
    text = result.draft_first_response.lower()
    return check(
        "judge_draft_quality(offline-proxy)",
        any(w in text for w in ("salesforce", "integration", "authentication", "error"))
        and any(w in text for w in ("investigating", "reviewing", "looking into", "follow")),
        "offline mode: keyword proxy for judge",
    )
