"""FastAPI service exposing Task 1 (triage) and Task 2 (account brief).

Run:  uvicorn api.main:app --port 8000
Docs: http://localhost:8000/docs
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

PROJECT_SRC = Path(__file__).resolve().parent.parent / "src"
if str(PROJECT_SRC) not in sys.path:
    sys.path.insert(0, str(PROJECT_SRC))

from fastapi import FastAPI, HTTPException  # noqa: E402
from fastapi.responses import StreamingResponse  # noqa: E402
from pydantic import BaseModel, Field  # noqa: E402

from support_ai.config import SETTINGS  # noqa: E402
from support_ai.prompts import registry as prompts  # noqa: E402
from support_ai.summarizer import generate_account_brief  # noqa: E402
from support_ai.triage import triage_ticket  # noqa: E402

app = FastAPI(
    title="Support & TAM AI Toolkit",
    version="1.0.0",
    description="Task 1: ticket triage agent | Task 2: TAM account health summariser",
)


class TicketIn(BaseModel):
    subject: str = Field(..., min_length=3, examples=["Cannot connect DataBridge Pro to Salesforce"])
    body: str = Field(..., min_length=3)
    ticket_id: str | None = None


@app.get("/health")
def health():
    return {"status": "ok", "llm_enabled": SETTINGS.llm_enabled,
            "model": SETTINGS.hf_model if SETTINGS.llm_enabled else "heuristic-fallback"}


@app.post("/triage")
def triage(ticket: TicketIn):
    try:
        result = triage_ticket(ticket.subject, ticket.body, ticket.ticket_id)
        return result.model_dump()
    except Exception as err:  # noqa: BLE001
        raise HTTPException(status_code=500, detail=str(err)) from err


@app.post("/triage/stream")
def triage_stream(ticket: TicketIn):
    """Streaming variant: emits NDJSON events.

    First event: full structured classification.
    Subsequent events: {"delta": "..."} chunks of the drafted first response.
    Final event: {"done": true}.
    """
    def generate():
        # Stage 1: classification + retrieval (non-streamed; it is structured JSON)
        result = triage_ticket(ticket.subject, ticket.body, ticket.ticket_id)
        yield json.dumps({"classification": result.model_dump(mode="json")}) + "\n"

        if not SETTINGS.llm_enabled:
            yield json.dumps({"delta": result.draft_first_response}) + "\n"
            yield json.dumps({"done": True}) + "\n"
            return

        # Stage 2: stream the first-response draft token-by-token
        from support_ai.kb import KnowledgeBase
        from support_ai.llm import get_client

        kb_ctx = KnowledgeBase.get().context_block(f"{ticket.subject} {ticket.body}", top_k=2)
        prompt = prompts.TRIAGE_RESPONSE.render(
            subject=ticket.subject, body=ticket.body[:1500], kb_context=kb_ctx or "(none)"
        )
        try:
            client = get_client()
            parts: list[str] = []
            for delta in client.stream([{"role": "user", "content": prompt}],
                                       temperature=SETTINGS.temperature_classify):
                parts.append(delta)
                yield json.dumps({"delta": delta}) + "\n"
        except Exception as err:  # noqa: BLE001 - degrade to full text on stream failure
            yield json.dumps({"delta": result.draft_first_response,
                              "note": f"stream failed ({err}); sent complete draft"}) + "\n"
        yield json.dumps({"done": True}) + "\n"

    return StreamingResponse(generate(), media_type="application/x-ndjson")


@app.get("/account-brief/{account_id}")
def account_brief(account_id: str):
    brief = generate_account_brief(account_id)
    if "(unknown" in brief.stats.company and not brief.stats.open_tickets_90d:
        raise HTTPException(status_code=404, detail=f"No account or tickets found for {account_id}")
    return brief.model_dump()
