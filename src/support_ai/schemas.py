"""Pydantic schemas for structured outputs (Task 1 triage, Task 2 brief)."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

Product = Literal["DataBridge Pro", "CloudSync", "AnalyticsHub", "SecureVault", "WorkflowEngine"]
Category = Literal[
    "Bug", "Feature Request", "How-To", "Performance", "Billing",
    "Integration", "Onboarding", "Data Loss",
]
Urgency = Literal["P1", "P2", "P3", "P4"]

TEAM_ROUTING: dict[str, str] = {
    "Billing": "Billing Operations",
    "Integration": "Integrations Engineering",
    "Data Loss": "Tier-2 Data Recovery",
    "Bug": "Tier-2 Product Engineering",
    "Performance": "Platform Performance Team",
    "How-To": "Tier-1 Support / Docs Team",
    "Feature Request": "Product Management",
    "Onboarding": "Customer Onboarding Team",
}

KB_DOC_BY_PRODUCT: dict[str, str] = {
    "databridge-pro": "DataBridge Pro",
    "cloudsync": "CloudSync",
    "analyticshub": "AnalyticsHub",
    "securevault": "SecureVault",
    "workflowengine": "WorkflowEngine",
}


class KBMatch(BaseModel):
    path: str
    section: str
    score: float
    excerpt: str


class TriageResult(BaseModel):
    ticket_id: str | None = None
    product: str
    product_area: str = ""
    category: Category | str
    urgency: Urgency | str
    reasoning: str
    known_issue_match: bool = False
    kb_matches: list[KBMatch] = Field(default_factory=list)
    recommended_team: str
    draft_first_response: str
    prompt_versions: dict[str, str] = Field(default_factory=dict)
    engine: Literal["llm", "heuristic"] = "llm"
    latency_s: float = 0.0


class RiskFlag(BaseModel):
    ticket_id: str
    signal_type: str
    quote: str
    severity: Literal["high", "medium"]
    source: Literal["ticket", "account_notes"] = "ticket"


class AccountStats(BaseModel):
    account_id: str
    company: str
    plan_tier: str
    tam: str
    arr_usd: int | None = None
    seats_licensed: int | None = None
    seats_active: int | None = None
    seat_utilisation: float | None = None
    health_status: str = "Unknown"
    usage_trend: str = "Unknown"
    nps_score: int | None = None
    open_tickets_90d: int = 0
    p1_count_90d: int = 0
    unresolved_count: int = 0
    top_category: str = "n/a"
    days_since_last_qbr: int | None = None
    days_to_renewal: int | None = None


class AccountBrief(BaseModel):
    account_id: str
    generated_at: str
    reference_time: str
    stats: AccountStats
    executive_summary: str
    open_risks: list[RiskFlag]
    talking_points: list[str]
    prompt_versions: dict[str, str] = Field(default_factory=dict)
    engine: Literal["llm", "heuristic"] = "llm"
    deterministic_rerun_hash: str | None = None
