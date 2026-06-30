from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import streamlit as st

from src.travel_agent.config import get_config, load_environment
from src.travel_agent.tools import load_json
from src.travel_agent.workflow import DATA_DIR, run_claim


st.set_page_config(
    page_title="Travel Reimbursement Approval Agent",
    layout="wide",
)


def format_inr(amount: float) -> str:
    return f"INR {amount:,.2f}"


def load_claims() -> list[dict[str, Any]]:
    return load_json(DATA_DIR / "claims.json")


def display_decision(decision: dict[str, Any]) -> None:
    status_color = {
        "Approve": "#146c43",
        "Partially Approve": "#8a5a00",
        "Reject": "#b42318",
        "Manual Review": "#5b4b8a",
    }.get(decision["decision"], "#333333")

    st.markdown(
        f"""
        <div class="decision-banner" style="border-left-color: {status_color};">
          <h3>{decision["decision"]}</h3>
          <p>{decision["explanation"]}</p>
        </div>
        """,
        unsafe_allow_html=True,
    )

    st.markdown(
        f"""
        <div class="amount-grid">
          <div class="amount-card"><span>Claimed</span><strong>{format_inr(decision["claimed_amount"])}</strong></div>
          <div class="amount-card"><span>Approved</span><strong>{format_inr(decision["approved_amount"])}</strong></div>
          <div class="amount-card"><span>Deducted</span><strong>{format_inr(decision["deducted_amount"])}</strong></div>
          <div class="amount-card"><span>Rejected</span><strong>{format_inr(decision["rejected_amount"])}</strong></div>
          <div class="amount-card"><span>Confidence</span><strong>{decision["confidence"]:.2f}</strong></div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    detail_tab, audit_tab, json_tab = st.tabs(["Decision Details", "Audit Trail", "Raw JSON"])
    with detail_tab:
        left, right = st.columns(2)
        with left:
            st.subheader("Routing")
            st.write(f"Approver: `{decision['approver']}`")
            st.write("Reason codes")
            st.code("\n".join(decision["reason_codes"]) or "None")
        with right:
            st.subheader("Policy Basis")
            st.write(", ".join(decision["policy_references"]))
            st.write("Missing documents")
            st.json(decision["missing_documents"])

    with audit_tab:
        for step in decision["audit_trail"]:
            with st.expander(step["tool"], expanded=False):
                st.json(step["result"])

    with json_tab:
        st.json(decision)


def main() -> None:
    load_environment()
    config = get_config()
    claims = load_claims()
    claim_ids = [claim["claim_id"] for claim in claims]

    st.markdown(
        """
        <style>
        .decision-banner {
            padding: 0.85rem 1rem;
            background: #f8fafc;
            color: #111827;
            border-left: 6px solid;
            border-radius: 0 6px 6px 0;
            margin-bottom: 0.85rem;
        }
        .decision-banner h3 {
            color: #111827;
            margin: 0;
            font-size: 1.35rem;
            line-height: 1.25;
        }
        .decision-banner p {
            color: #374151;
            margin: 0.35rem 0 0 0;
            line-height: 1.45;
        }
        .amount-grid {
            display: grid;
            grid-template-columns: repeat(5, minmax(112px, 1fr));
            gap: 0.75rem;
            margin: 0.5rem 0 1.25rem 0;
        }
        .amount-card {
            border: 1px solid rgba(148, 163, 184, 0.35);
            border-radius: 6px;
            padding: 0.7rem 0.8rem;
            background: rgba(15, 23, 42, 0.18);
            min-width: 0;
        }
        .amount-card span {
            display: block;
            color: #9ca3af;
            font-size: 0.78rem;
            margin-bottom: 0.2rem;
        }
        .amount-card strong {
            display: block;
            color: inherit;
            font-size: clamp(1rem, 1.4vw, 1.45rem);
            line-height: 1.2;
            white-space: normal;
            overflow-wrap: anywhere;
        }
        @media (max-width: 900px) {
            .amount-grid {
                grid-template-columns: repeat(2, minmax(0, 1fr));
            }
        }
        </style>
        """,
        unsafe_allow_html=True,
    )

    st.title("Travel Reimbursement Approval Agent")
    st.caption("AI-assisted policy evaluation with deterministic tools, structured output, and optional LLM explanation.")

    with st.sidebar:
        st.header("Demo Controls")
        selected_claim_id = st.selectbox("Sample claim", claim_ids)
        use_llm = st.toggle(
            "Use LLM explanation",
            value=config.use_llm,
            help="Requires OPENAI_API_KEY in .env. The tools still decide the outcome.",
        )
        st.divider()
        st.write("Environment")
        st.text_input("Model", value=config.openai_model, disabled=True)
        st.text_input("API key loaded", value="Yes" if config.openai_api_key else "No", disabled=True)

    selected_claim = next(claim for claim in claims if claim["claim_id"] == selected_claim_id)

    claim_col, result_col = st.columns([0.95, 1.35], gap="large")
    with claim_col:
        st.subheader("Claim Input")
        edited_claim = st.text_area(
            "Claim JSON",
            value=json.dumps(selected_claim, indent=2),
            height=520,
            label_visibility="visible",
        )
        run_clicked = st.button("Evaluate Claim", type="primary", use_container_width=True)

    with result_col:
        st.subheader("Recommendation")
        if run_clicked:
            try:
                raw_claim = json.loads(edited_claim)
                decision = run_claim(raw_claim, use_llm=use_llm)
                display_decision(decision)
            except Exception as exc:
                st.error(f"Unable to evaluate claim: {exc}")
        else:
            st.info("Select or edit a claim, then evaluate it.")


if __name__ == "__main__":
    main()
