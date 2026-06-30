from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Callable

from .config import get_config, load_environment
from .models import AgentState, Decision, parse_claim
from .tools import (
    approval_threshold_check,
    duplicate_detector,
    limit_checker,
    load_json,
    load_policy,
    output_validator,
    policy_lookup,
    receipt_completeness_check,
)


DATA_DIR = Path(__file__).resolve().parents[2] / "data"


def _audit(state: AgentState, tool_name: str, result: Any) -> None:
    state.audit_trail.append({"tool": tool_name, "result": result})


def retrieve_policy_node(resources: dict[str, Any]) -> Callable[[AgentState], AgentState]:
    def node(state: AgentState) -> AgentState:
        result = policy_lookup(state.claim, resources["policy"], resources["limits"])
        state.policy_context = result
        _audit(state, "policy_lookup", result)
        return state

    return node


def plan_tools_node(state: AgentState) -> AgentState:
    categories = {item.category for item in state.claim.items}
    plan = ["receipt_completeness_check", "limit_checker", "duplicate_detector", "approval_threshold_check"]
    if not state.claim.trip_approved:
        plan.append("policy_exception_review")
    if categories.intersection({"airfare", "hotel", "taxi"}):
        plan.append("travel_category_receipt_review")
    state.tool_plan = plan
    _audit(state, "agent_tool_plan", {"selected_tools": plan})
    return state


def run_tools_node(resources: dict[str, Any]) -> Callable[[AgentState], AgentState]:
    def node(state: AgentState) -> AgentState:
        receipt_result = receipt_completeness_check(state.claim, resources["limits"])
        limit_result = limit_checker(state.claim, resources["limits"])
        duplicate_result = duplicate_detector(state.claim, resources["history"])
        threshold_result = approval_threshold_check(limit_result["approved_before_review"], resources["limits"])

        state.tool_results = {
            "receipt_completeness_check": receipt_result,
            "limit_checker": limit_result,
            "duplicate_detector": duplicate_result,
            "approval_threshold_check": threshold_result,
        }
        for tool_name, result in state.tool_results.items():
            _audit(state, tool_name, result)
        return state

    return node


def decide_node(state: AgentState) -> AgentState:
    claim = state.claim
    receipt = state.tool_results["receipt_completeness_check"]
    limits = state.tool_results["limit_checker"]
    duplicates = state.tool_results["duplicate_detector"]
    threshold = state.tool_results["approval_threshold_check"]

    claimed_amount = claim.claimed_amount
    rejected_amount = round(sum(item["amount"] for item in limits["rejected_items"]), 2)
    deducted_amount = round(sum(item["deducted"] for item in limits["deductions"]), 2)
    approved_amount = round(limits["approved_before_review"], 2)

    reason_codes = []
    policy_refs = {entry["policy_ref"] for entry in state.policy_context}
    missing_documents = receipt["missing_documents"]

    if duplicates["exact_matches"]:
        decision = Decision.REJECT
        approved_amount = 0.0
        rejected_amount = claimed_amount
        reason_codes.append("DUPLICATE_CLAIM")
    elif limits["rejected_items"] and approved_amount <= 0:
        decision = Decision.REJECT
        rejected_amount = claimed_amount
        reason_codes.append("NON_REIMBURSABLE_ONLY")
    elif missing_documents or receipt["mismatches"] or duplicates["possible_matches"] or not claim.trip_approved or threshold["manual_review"]:
        decision = Decision.MANUAL_REVIEW
        reason_codes.append("REQUIRES_HUMAN_REVIEW")
        if missing_documents:
            reason_codes.append("MISSING_REQUIRED_RECEIPTS")
        if receipt["mismatches"]:
            reason_codes.append("RECEIPT_METADATA_CONFLICT")
        if duplicates["possible_matches"]:
            reason_codes.append("POSSIBLE_DUPLICATE")
        if not claim.trip_approved:
            reason_codes.append("TRIP_NOT_PRE_APPROVED")
        if threshold["manual_review"]:
            reason_codes.append("CFO_THRESHOLD")
    elif limits["deductions"] or limits["rejected_items"]:
        decision = Decision.PARTIALLY_APPROVE
        reason_codes.append("POLICY_LIMIT_DEDUCTION")
    else:
        decision = Decision.APPROVE
        reason_codes.append("WITHIN_POLICY")

    for result in [receipt, limits, duplicates]:
        policy_refs.update(result.get("policy_refs", []))
    policy_refs.add(threshold["policy_ref"])

    confidence = _confidence(decision, receipt, limits, duplicates, claim.trip_approved, threshold)
    explanation = _build_explanation(decision, approved_amount, deducted_amount, rejected_amount, reason_codes)

    state.decision = {
        "claim_id": claim.claim_id,
        "decision": decision.value,
        "claimed_amount": claimed_amount,
        "approved_amount": approved_amount if decision != Decision.REJECT else 0.0,
        "deducted_amount": deducted_amount,
        "rejected_amount": rejected_amount,
        "missing_documents": missing_documents,
        "policy_references": sorted(policy_refs),
        "reason_codes": reason_codes,
        "confidence": confidence,
        "explanation": explanation,
        "approver": threshold["approver"],
        "audit_trail": state.audit_trail,
    }
    _audit(
        state,
        "decision_synthesis",
        {
            "decision": state.decision["decision"],
            "approved_amount": state.decision["approved_amount"],
            "reason_codes": state.decision["reason_codes"],
        },
    )
    return state


def validate_output_node(state: AgentState) -> AgentState:
    if state.decision is None:
        raise ValueError("No decision was generated")
    state.decision["audit_trail"] = state.audit_trail
    state.decision = output_validator(state.decision)
    return state


def llm_explanation_node(state: AgentState) -> AgentState:
    load_environment()
    config = get_config()
    if state.decision is None or not os.getenv("OPENAI_API_KEY"):
        return state

    try:
        from langchain_openai import ChatOpenAI
    except Exception:
        return state

    prompt = (
        "You are explaining a travel reimbursement decision to an approver. "
        "Do not change the decision, amounts, policy references, or reason codes. "
        "Write one concise business explanation.\n\n"
        f"Decision payload: {state.decision}"
    )
    model = ChatOpenAI(model=config.openai_model, temperature=0)
    response = model.invoke(prompt)
    state.decision["explanation"] = getattr(response, "content", str(response)).strip()
    _audit(state, "langchain_llm_explanation", {"used": True})
    return state


def _confidence(
    decision: Decision,
    receipt: dict[str, Any],
    limits: dict[str, Any],
    duplicates: dict[str, Any],
    trip_approved: bool,
    threshold: dict[str, Any],
) -> float:
    score = 0.92
    if decision == Decision.MANUAL_REVIEW:
        score = 0.62
    if receipt["missing_documents"]:
        score -= 0.12
    if receipt["mismatches"]:
        score -= 0.10
    if duplicates["possible_matches"]:
        score -= 0.15
    if not trip_approved:
        score -= 0.12
    if threshold["manual_review"]:
        score -= 0.10
    if limits["rejected_items"] and decision == Decision.REJECT:
        score = 0.9
    if duplicates["exact_matches"]:
        score = 0.96
    return round(max(0.35, min(0.98, score)), 2)


def _build_explanation(
    decision: Decision,
    approved_amount: float,
    deducted_amount: float,
    rejected_amount: float,
    reason_codes: list[str],
) -> str:
    if decision == Decision.APPROVE:
        return f"Claim is within policy and may be approved for INR {approved_amount:.2f}."
    if decision == Decision.PARTIALLY_APPROVE:
        return f"Claim is eligible with policy deductions of INR {deducted_amount:.2f}; approve INR {approved_amount:.2f}."
    if decision == Decision.REJECT:
        return f"Claim should be rejected for INR {rejected_amount:.2f}; reasons: {', '.join(reason_codes)}."
    return f"Claim needs manual review before reimbursement; reasons: {', '.join(reason_codes)}."


def load_resources(data_dir: Path = DATA_DIR) -> dict[str, Any]:
    return {
        "policy": load_policy(data_dir / "policy.md"),
        "limits": load_json(data_dir / "limits.json"),
        "history": load_json(data_dir / "duplicate_history.json"),
        "claims": load_json(data_dir / "claims.json"),
    }


def build_langgraph_app(resources: dict[str, Any], use_llm: bool = False) -> Any | None:
    try:
        from langgraph.graph import END, StateGraph
    except Exception:
        return None

    graph = StateGraph(AgentState)
    graph.add_node("retrieve_policy", retrieve_policy_node(resources))
    graph.add_node("plan_tools", plan_tools_node)
    graph.add_node("run_tools", run_tools_node(resources))
    graph.add_node("decide", decide_node)
    if use_llm:
        graph.add_node("llm_explanation", llm_explanation_node)
    graph.add_node("validate_output", validate_output_node)

    graph.set_entry_point("retrieve_policy")
    graph.add_edge("retrieve_policy", "plan_tools")
    graph.add_edge("plan_tools", "run_tools")
    graph.add_edge("run_tools", "decide")
    if use_llm:
        graph.add_edge("decide", "llm_explanation")
        graph.add_edge("llm_explanation", "validate_output")
    else:
        graph.add_edge("decide", "validate_output")
    graph.add_edge("validate_output", END)
    return graph.compile()


def run_claim(raw_claim: dict[str, Any], data_dir: Path = DATA_DIR, use_llm: bool = False) -> dict[str, Any]:
    resources = load_resources(data_dir)
    state = AgentState(claim=parse_claim(raw_claim))
    app = build_langgraph_app(resources, use_llm=use_llm)

    if app is not None:
        result = app.invoke(state)
        if isinstance(result, AgentState):
            return result.decision or {}
        return result["decision"]

    for node in [
        retrieve_policy_node(resources),
        plan_tools_node,
        run_tools_node(resources),
        decide_node,
        llm_explanation_node if use_llm else None,
        validate_output_node,
    ]:
        if node is not None:
            state = node(state)
    return state.decision or {}
