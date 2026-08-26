"""Prompt registry with explicit version identifiers.

Every prompt used by the pipeline is registered here with a semantic version.
Bump the version and add a CHANGELOG.md entry whenever wording changes so
eval runs remain traceable to exact prompt text (see prompts/CHANGELOG.md).
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Prompt:
    name: str
    version: str
    template: str

    def render(self, **kwargs) -> str:
        return self.template.format(**kwargs)


TRIAGE_CLASSIFY = Prompt(
    name="triage.classify",
    version="1.2.0",
    template="""You are a senior technical support triage engine for a B2B SaaS company.

Classify the support ticket below.

Return ONLY a JSON object with exactly these keys:
{{
  "product": one of ["DataBridge Pro", "CloudSync", "AnalyticsHub", "SecureVault", "WorkflowEngine"],
  "product_area": short module name within the product (e.g. "Connectors", "Data Ingestion", "SSO", "Dashboards"),
  "category": one of ["Bug", "Feature Request", "How-To", "Performance", "Billing", "Integration", "Onboarding", "Data Loss"],
  "urgency": one of ["P1", "P2", "P3", "P4"],
  "reasoning": 1-3 sentence justification citing concrete evidence from the ticket
}}

Urgency rubric:
- P1: production down / data loss in progress / security incident / complete blocker, no workaround
- P2: major feature broken or many users blocked; painful workaround exists
- P3: moderate issue with an acceptable workaround; single user or non-critical module
- P4: cosmetic issues, questions, enhancement requests with no time pressure

Note: marketing-style urgency ("ASAP", "urgent") alone is NOT P1 - judge by actual impact described.
If the ticket text is ambiguous, choose the most probable interpretation and say so in reasoning.

TICKET SUBJECT: {subject}
TICKET BODY: {body}

JSON:""",
)

TRIAGE_RESPONSE = Prompt(
    name="triage.first_response",
    version="1.1.0",
    template="""You are a tier-1 support engineer writing the FIRST reply to a customer ticket.
Tone: empathetic, concise, professional. No invented facts. Reference only what the
customer said and the troubleshooting knowledge below.

Known-issue context retrieved from our knowledge base (may be empty):
--- KB CONTEXT ---
{kb_context}
------------------

Ticket subject: {subject}
Ticket body: {body}

Write a draft first-response message (80-150 words) that:
1. Acknowledges the specific problem they describe
2. States what we are doing next (investigating / known issue / escalation path)
3. Gives any workaround from the KB context if applicable, clearly labelled as such
4. Sets expectation for follow-up

Return ONLY the message text.""",
)

RISK_FLAGS = Prompt(
    name="brief.risk_flags",
    version="1.0.0",
    template="""You are a Technical Account Manager assistant reviewing tickets from ONE account
for churn / escalation risk signals.

For each ticket below decide if it contains a churn-risk or escalation signal,
such as: cancellation intent, competitor evaluation, executive frustration,
legal/refund threat, repeated P1s, data loss, SLA breach complaints.

Return ONLY a JSON array; one object per RISKY ticket (empty array if none):
[
  {{
    "ticket_id": "...",
    "signal_type": one of ["churn_intent", "competitor_evaluation", "executive_escalation",
                            "reliability", "data_risk", "sla_breach"],
    "quote": "<verbatim sentence copied exactly from that ticket's body>",
    "severity": "high" | "medium"
  }}
]

Rules:
- quote MUST be copied character-for-character from the ticket body provided.
- Do not flag neutral informational tickets.

TICKETS:
{tickets}""",
)

EXEC_SUMMARY = Prompt(
    name="brief.exec_summary",
    version="1.0.0",
    template="""You are writing the executive summary section of a TAM account brief.
Facts (computed deterministically from data, treat as ground truth):
{facts}

Write 3-5 sentences summarising account health: overall trajectory, notable risks,
and momentum since the last QBR. Be factual, no hedging, no bullet points.
Return ONLY the summary text.""",
)

TALKING_POINTS = Prompt(
    name="brief.talking_points",
    version="1.0.0",
    template="""You are preparing talking points for a TAM ahead of a QBR call with this customer.

Account facts:
{facts}

Flagged risks:
{risks}

Knowledge-base guidance relevant to their products/issues:
{kb_context}

Produce 4-6 concise talking points, each starting with "- ". Order them by importance.
Ground every point in the facts/risks above. Return ONLY the bullet list.""",
)
