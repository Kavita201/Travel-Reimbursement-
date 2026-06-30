from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any


class Decision(str, Enum):
    APPROVE = "Approve"
    PARTIALLY_APPROVE = "Partially Approve"
    REJECT = "Reject"
    MANUAL_REVIEW = "Manual Review"


@dataclass
class ClaimItem:
    item_id: str
    category: str
    vendor: str
    date: str
    amount: float
    receipt_attached: bool
    receipt_id: str | None = None
    notes: str = ""


@dataclass
class Claim:
    claim_id: str
    employee_id: str
    employee_name: str
    business_purpose: str
    trip_approved: bool
    destination: str
    start_date: str
    end_date: str
    items: list[ClaimItem]

    @property
    def claimed_amount(self) -> float:
        return round(sum(item.amount for item in self.items), 2)


@dataclass
class AgentState:
    claim: Claim
    policy_context: list[dict[str, str]] = field(default_factory=list)
    tool_plan: list[str] = field(default_factory=list)
    tool_results: dict[str, Any] = field(default_factory=dict)
    decision: dict[str, Any] | None = None
    audit_trail: list[dict[str, Any]] = field(default_factory=list)


def parse_claim(raw: dict[str, Any]) -> Claim:
    required = [
        "claim_id",
        "employee_id",
        "employee_name",
        "business_purpose",
        "trip_approved",
        "destination",
        "start_date",
        "end_date",
        "items",
    ]
    missing = [field_name for field_name in required if field_name not in raw]
    if missing:
        raise ValueError(f"Claim missing required fields: {', '.join(missing)}")

    items = []
    for raw_item in raw["items"]:
        for field_name in ["item_id", "category", "vendor", "date", "amount", "receipt_attached"]:
            if field_name not in raw_item:
                raise ValueError(f"Claim item missing required field: {field_name}")
        items.append(
            ClaimItem(
                item_id=str(raw_item["item_id"]),
                category=str(raw_item["category"]).lower(),
                vendor=str(raw_item["vendor"]),
                date=str(raw_item["date"]),
                amount=float(raw_item["amount"]),
                receipt_attached=bool(raw_item["receipt_attached"]),
                receipt_id=raw_item.get("receipt_id"),
                notes=str(raw_item.get("notes", "")),
            )
        )

    return Claim(
        claim_id=str(raw["claim_id"]),
        employee_id=str(raw["employee_id"]),
        employee_name=str(raw["employee_name"]),
        business_purpose=str(raw["business_purpose"]),
        trip_approved=bool(raw["trip_approved"]),
        destination=str(raw["destination"]),
        start_date=str(raw["start_date"]),
        end_date=str(raw["end_date"]),
        items=items,
    )


def validate_decision_output(output: dict[str, Any]) -> dict[str, Any]:
    required = {
        "claim_id",
        "decision",
        "claimed_amount",
        "approved_amount",
        "deducted_amount",
        "rejected_amount",
        "missing_documents",
        "policy_references",
        "reason_codes",
        "confidence",
        "explanation",
        "approver",
        "audit_trail",
    }
    missing = sorted(required - set(output))
    if missing:
        raise ValueError(f"Decision output missing fields: {', '.join(missing)}")

    if output["decision"] not in [decision.value for decision in Decision]:
        raise ValueError(f"Invalid decision: {output['decision']}")

    for amount_key in ["claimed_amount", "approved_amount", "deducted_amount", "rejected_amount"]:
        output[amount_key] = round(float(output[amount_key]), 2)
        if output[amount_key] < 0:
            raise ValueError(f"{amount_key} cannot be negative")

    output["confidence"] = round(float(output["confidence"]), 2)
    output["confidence"] = max(0.0, min(1.0, output["confidence"]))

    for list_key in ["missing_documents", "policy_references", "reason_codes", "audit_trail"]:
        if not isinstance(output[list_key], list):
            raise ValueError(f"{list_key} must be a list")

    return output

