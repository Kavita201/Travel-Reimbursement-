from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .models import Claim, validate_decision_output


POLICY_SECTIONS = {
    "P1": "Eligible Business Travel",
    "P2": "Receipts",
    "P3": "Category Limits",
    "P4": "Non-Reimbursable Expenses",
    "P5": "Duplicate Claims",
    "P6": "Approval Matrix",
    "P7": "Policy Exceptions",
}


def load_json(path: Path) -> Any:
    with path.open("r", encoding="utf-8") as file:
        return json.load(file)


def load_policy(path: Path) -> dict[str, str]:
    text = path.read_text(encoding="utf-8")
    sections: dict[str, str] = {}
    current_ref: str | None = None
    buffer: list[str] = []

    for line in text.splitlines():
        if line.startswith("## P"):
            if current_ref:
                sections[current_ref] = "\n".join(buffer).strip()
            current_ref = line.split()[1]
            buffer = [line.strip("# ").strip()]
        elif current_ref:
            buffer.append(line)

    if current_ref:
        sections[current_ref] = "\n".join(buffer).strip()

    return sections


def policy_lookup(claim: Claim, policy_sections: dict[str, str], limits: dict[str, Any]) -> list[dict[str, str]]:
    refs = {"P1", "P2", "P3", "P6", "P7"}
    categories = {item.category for item in claim.items}

    if categories.intersection(set(limits["non_reimbursable_categories"])):
        refs.add("P4")

    if not claim.trip_approved:
        refs.add("P7")

    refs.add("P5")

    return [
        {
            "policy_ref": ref,
            "title": POLICY_SECTIONS.get(ref, ref),
            "text": policy_sections.get(ref, ""),
        }
        for ref in sorted(refs)
    ]


def receipt_completeness_check(claim: Claim, limits: dict[str, Any]) -> dict[str, Any]:
    missing_documents = []
    mismatches = []

    for item in claim.items:
        threshold = limits["meal_receipt_required_above"] if item.category == "meal" else limits["receipt_required_above"]
        receipt_required = item.category in {"airfare", "hotel", "taxi"} or item.amount > threshold
        if receipt_required and not item.receipt_attached:
            missing_documents.append(
                {
                    "item_id": item.item_id,
                    "category": item.category,
                    "amount": item.amount,
                    "reason": f"Receipt required above INR {threshold} or for travel category",
                    "policy_ref": "P2",
                }
            )
        if item.receipt_attached and not item.receipt_id:
            mismatches.append(
                {
                    "item_id": item.item_id,
                    "reason": "Receipt attachment is marked present but no receipt_id was supplied",
                    "policy_ref": "P7",
                }
            )

    return {
        "missing_documents": missing_documents,
        "mismatches": mismatches,
        "passed": not missing_documents and not mismatches,
        "policy_refs": ["P2", "P7"] if mismatches else ["P2"],
    }


def limit_checker(claim: Claim, limits: dict[str, Any]) -> dict[str, Any]:
    deductions = []
    rejected_items = []
    approved_amount = 0.0

    non_reimbursable = set(limits["non_reimbursable_categories"])
    category_limits = limits["category_limits"]

    for item in claim.items:
        if item.category in non_reimbursable:
            rejected_items.append(
                {
                    "item_id": item.item_id,
                    "category": item.category,
                    "amount": item.amount,
                    "reason": "Non-reimbursable category",
                    "policy_ref": "P4",
                }
            )
            continue

        limit_info = category_limits.get(item.category)
        limit_value = limit_info.get("limit") if limit_info else None

        if limit_value is not None and item.amount > float(limit_value):
            approved_amount += float(limit_value)
            deductions.append(
                {
                    "item_id": item.item_id,
                    "category": item.category,
                    "claimed": item.amount,
                    "approved": float(limit_value),
                    "deducted": round(item.amount - float(limit_value), 2),
                    "reason": f"Exceeds category limit of INR {limit_value}",
                    "policy_ref": limit_info.get("policy_ref", "P3"),
                }
            )
        else:
            approved_amount += item.amount

    return {
        "approved_before_review": round(approved_amount, 2),
        "deductions": deductions,
        "rejected_items": rejected_items,
        "policy_refs": sorted({entry["policy_ref"] for entry in deductions + rejected_items} or {"P3"}),
    }


def duplicate_detector(claim: Claim, history: list[dict[str, Any]]) -> dict[str, Any]:
    exact_matches = []
    possible_matches = []

    for item in claim.items:
        for historical in history:
            same_employee = historical["employee_id"] == claim.employee_id
            same_receipt = item.receipt_id and item.receipt_id == historical.get("receipt_id")
            same_core = (
                same_employee
                and item.vendor.lower() == historical["vendor"].lower()
                and item.date == historical["date"]
                and item.category == historical["category"]
            )
            if same_receipt or (same_core and float(item.amount) == float(historical["amount"])):
                exact_matches.append(
                    {
                        "item_id": item.item_id,
                        "matched_claim_id": historical["claim_id"],
                        "receipt_id": item.receipt_id,
                        "policy_ref": "P5",
                    }
                )
            elif same_core and abs(float(item.amount) - float(historical["amount"])) <= 100:
                possible_matches.append(
                    {
                        "item_id": item.item_id,
                        "matched_claim_id": historical["claim_id"],
                        "reason": "Similar employee, vendor, date, category, and near amount",
                        "policy_ref": "P5",
                    }
                )

    return {
        "exact_matches": exact_matches,
        "possible_matches": possible_matches,
        "passed": not exact_matches and not possible_matches,
        "policy_refs": ["P5"],
    }


def approval_threshold_check(amount: float, limits: dict[str, Any]) -> dict[str, Any]:
    for row in limits["approval_matrix"]:
        max_amount = row["max_amount"]
        if max_amount is None or amount <= float(max_amount):
            return {
                "approver": row["approver"],
                "manual_review": bool(row["manual_review"]),
                "policy_ref": row["policy_ref"],
            }
    raise ValueError("Approval matrix is empty or invalid")


def output_validator(output: dict[str, Any]) -> dict[str, Any]:
    return validate_decision_output(output)

