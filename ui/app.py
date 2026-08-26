"""Thin Streamlit demo — usable by a non-technical TAM or support agent.

Run:  streamlit run ui/app.py
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

import streamlit as st  # noqa: E402

from support_ai.config import SETTINGS  # noqa: E402
from support_ai.summarizer import load_accounts, generate_account_brief  # noqa: E402
from support_ai.triage import triage_ticket  # noqa: E402

st.set_page_config(page_title="Support & TAM AI", page_icon="🛟", layout="wide")

URGENCY_COLORS = {"P1": "🔴", "P2": "🟠", "P3": "🟡", "P4": "🟢"}


def sidebar():
    with st.sidebar:
        st.title("🛟 Support & TAM AI")
        mode = "LLM ({})".format(SETTINGS.hf_model.split("/")[-1]) if SETTINGS.llm_enabled else "Heuristic fallback"
        st.markdown(f"**Engine:** {mode}")
        if not SETTINGS.llm_enabled:
            st.warning("No `HF_TOKEN` found — running rule-based fallback. "
                       "See `.env.example`.")
        st.divider()
        st.caption("Tasks: 1) Ticket triage · 2) Account brief · 3) Evals · 4) Design note")
    return mode


def triage_tab():
    st.header("Ticket Triage Agent")
    st.caption("Paste an incoming ticket — get classification, known-issue matches, routing and a draft reply.")

    col1, col2 = st.columns([1, 1])
    with col1:
        subject = st.text_input(
            "Subject",
            value="Billing question about SecureVault invoice",
        )
        body = st.text_area(
            "Ticket body",
            height=220,
            value=("Hi,\n\nI have a question about our latest invoice (Invoice #49829). We were charged "
                   "for 282 seats but only have 275 active users.\n\nCould you clarify the billing logic "
                   "and process a credit if applicable?"),
        )
        run = st.button("Triage ticket ▶", type="primary", use_container_width=True)

    if run and subject and body:
        with st.spinner("Triaging..."):
            result = triage_ticket(subject, body)
        with col2:
            u = URGENCY_COLORS.get(result.urgency, "⚪")
            st.success(f"{u} **{result.urgency}** · {result.category} · {result.product}"
                       f"{(' / ' + result.product_area) if result.product_area else ''}")
            st.markdown(f"**Route to:** {result.recommended_team}")
            st.markdown(f"**Why:** {result.reasoning}")
            if result.known_issue_match:
                st.info("📚 Known issue match found:")
                for m in result.kb_matches[:2]:
                    st.markdown(f"- `{m.path}` — {m.section} (score {m.score})")
            st.markdown("**Draft first response**")
            st.text_area("(editable)", value=result.draft_first_response, height=190,
                         key="draft_out")
            st.download_button("Download triage JSON", data=result.model_dump_json(indent=2),
                               file_name="triage_result.json")


def brief_tab():
    st.header("TAM Account Health Brief")
    accounts = load_accounts()
    by_id = {a["account_id"]: f"{a['account_id']} — {a['company']} ({a['health_status']})"
             for a in accounts}
    sel = st.selectbox("Account", options=list(by_id), format_func=lambda x: by_id[x],
                       index=0)
    custom = st.text_input("…or any account id (e.g. ACC-9999 to see graceful degradation)")
    account_id = custom.strip() or sel

    stream_mode = st.toggle("Stream generation (bonus demo)")
    go = st.button("Generate brief ▶", type="primary")

    if go:
        placeholder = st.empty()
        with st.spinner("Building brief..."):
            if not stream_mode:
                brief = generate_account_brief(account_id)
                _render_brief(brief.model_dump(), placeholder)
            else:
                chunks = []
                # Simulated progressive render of the deterministic pipeline stages.
                with placeholder.container():
                    box = st.empty()
                    box.info("Stage 1/3 — computing 90-day stats & risk signals...")
                    brief = generate_account_brief(account_id)
                    box.info("Stage 2/3 — drafting executive summary...")
                    text = ""
                    words = brief.executive_summary.split()
                    for i, w in enumerate(words):
                        text = " ".join(words[: i + 1])
                        box.markdown(f"**Executive summary (streaming):**\n\n{text} ▌")
                    box.empty()
                    _render_brief(brief.model_dump(), st.container())


def _render_brief(b: dict, container):
    with container:
        s = b["stats"]
        c1, c2, c3, c4 = st.columns(4)
        c1.metric("Health", s["health_status"])
        c2.metric("Usage trend", s["usage_trend"])
        c3.metric("ARR", f"${s['arr_usd']:,}" if s["arr_usd"] else "n/a")
        util = s["seat_utilisation"]
        c4.metric("Seat utilisation", f"{util:.0%}" if util is not None else "n/a")

        st.subheader("Executive summary")
        st.write(b["executive_summary"])

        st.subheader(f"Open risks & flagged issues ({len(b['open_risks'])})")
        if not b["open_risks"]:
            st.markdown("_No churn/escalation signals detected._")
        for f in b["open_risks"]:
            sev = "🔥 high" if f["severity"] == "high" else "⚠️ medium"
            src = "account note" if f["source"] == "account_notes" else f["ticket_id"]
            with st.expander(f"{sev} · {f['signal_type']} · {src}"):
                st.markdown(f"> {f['quote']}")

        st.subheader("Recommended talking points")
        for p in b["talking_points"]:
            st.markdown(f"- {p}")

        with st.expander("Raw JSON"):
            st.json(json.dumps(b, indent=2, default=str))


def main():
    sidebar()
    tab1, tab2 = st.tabs(["🎫 Ticket triage (Task 1)", "📈 Account brief (Task 2)"])
    with tab1:
        triage_tab()
    with tab2:
        brief_tab()


if __name__ == "__main__":
    main()
