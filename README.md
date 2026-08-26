# Support & TAM AI Toolkit

Production-grade LLM tooling for internal Technical Support and Technical Account
Management teams. Built for the **US Delivery Internship — Technical Task Round**.

| Task | What | Where |
|------|------|-------|
| 1 — Ticket triage agent (30) | Classify product/category/urgency + KB known-issue match + routing + drafted first response | `src/support_ai/triage.py`, REST: `api/main.py` |
| 2 — TAM account brief (25) | Deterministic 3-section QBR brief with verbatim-quote churn flags | `src/support_ai/summarizer.py` |
| 3 — Eval harness (20) | 14 cases across both tasks, rule-based + LLM-as-judge, JSON/MD reports | `evals/`, reports at repo root |
| 4 — Design note (15) | Failure modes, latency trade-offs, PII, scaling (~600 words) | [DESIGN.md](DESIGN.md) |

**Bonus implemented:** Streamlit UI (+5), streaming output (+3), GitHub Actions CI running evals on every push (+2), prompt version registry with changelog (+2).

---

## Quickstart

```bash
pip install -r requirements.txt
cp .env.example .env        # add your HF_TOKEN (optional but recommended)
```

> **No token? Everything still runs.** Without `HF_TOKEN` the pipeline uses a
> transparent rule-based fallback engine (same schemas, labelled
> `engine="heuristic"`). CI relies on this; locally you get the full LLM path by
> setting the token.

### Single entry points

```bash
# Task 1+2 demo (used in the Loom walkthrough)
python scripts/sample_run.py

# REST API — http://localhost:8000/docs
uvicorn api.main:app --port 8000

# Evaluation harness → writes eval_report.json / eval_report.md
python evals/run.py                 # full (LLM-as-judge when HF_TOKEN present)
python evals/run.py --quick         # offline mode (CI default)

# Unit tests
pytest tests/ -q

# Bonus UI
streamlit run ui/app.py
```

## API surface

| Endpoint | Purpose |
|----------|---------|
| `POST /triage` | `{subject, body, ticket_id?}` → structured triage |
| `POST /triage/stream` | Same, NDJSON streaming of classification + drafted reply |
| `GET /account-brief/{account_id}` | Deterministic account health brief |
| `GET /health` | Liveness + engine mode |

Sample:

```bash
curl -X POST localhost:8000/triage -H "Content-Type: application/json" \
  -d '{"subject":"SSO broken for new users","body":"SAML login fails since this morning for all new hires. Production impact, no workaround."}'
```

```json
{
  "product": "SecureVault",
  "category": "Bug",
  "urgency": "P1",
  "reasoning": "Authentication is fully blocked for a user cohort with no workaround...",
  "known_issue_match": true,
  "kb_matches": [{"path": "troubleshooting/authentication-sso.md", ...}],
  "recommended_team": "Tier-2 Product Engineering + Incident Response",
  "draft_first_response": "Thanks for flagging this...",
  "prompt_versions": {"triage.classify": "1.2.0"},
  "engine": "llm"
}
```

## Architecture notes

- **Retrieval** — pure-Python BM25 over KB chunks split on `---` per `DATA_SCHEMA.md`; deterministic, zero network cost, heading metadata preserved.
- **Determinism (Task 2)** — statistics computed in code; LLM calls pinned to `temperature=0` + fixed seed; final brief assembled from templates; `deterministic_rerun_hash` lets anyone verify byte-stability (`evals` asserts it).
- **Quote integrity** — model-extracted quotes are validated verbatim against ticket bodies/account notes at generation time; paraphrased quotes are repaired against source sentences or dropped.
- **Dataset clock** — "last 90 days" anchors to the newest ticket in the frozen dataset rather than wall-clock time, so windows stay meaningful.
- **Data gaps** — tickets referencing missing accounts degrade gracefully (documented intentional gap in the mock data).
- **Prompt versioning** — every prompt has an ID + semver in `src/support_ai/prompts/registry.py`; changes logged in `prompts/CHANGELOG.md`; outputs embed the versions used.

## Evaluation results

See [`eval_report.md`](eval_report.md) / [`eval_report.json`](eval_report.json).
Latest offline run: **14/14 cases passed, mean quality 1.00** (2 adversarial triage cases, 1 adversarial brief case). With `HF_TOKEN` configured, rerun `python evals/run.py` for LLM-judged quality scores.

## Repository map

```
├── api/main.py               FastAPI service
├── src/support_ai/           core package (config, llm, kb, triage, summarizer, prompts)
├── evals/                    harness, judges, case suites, runner
├── scripts/sample_run.py     single-command demo
├── tests/                    pytest unit suite (offline)
├── ui/app.py                 Streamlit demo
├── .github/workflows/ci.yml  unit tests + offline evals per push
├── data/ · knowledge-base/   provided mock dataset (unchanged)
└── DESIGN.md                 Task 4 design note
```

## Submission checklist

- [x] Runs from clean `pip install -r requirements.txt` + single command per feature
- [x] `.env.example` present; real secrets never committed
- [x] `eval_report.json` + `eval_report.md` at repo root
- [x] Design note included ([DESIGN.md](DESIGN.md))
- [ ] **Loom video (3–6 min)** — record using `scripts/sample_run.py`, `streamlit run ui/app.py`, then show `eval_report.md`
