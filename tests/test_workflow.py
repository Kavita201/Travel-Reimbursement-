from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.travel_agent.tools import load_json
from src.travel_agent.workflow import DATA_DIR, run_claim


def decision_for(claim_id: str) -> dict:
    claims = load_json(DATA_DIR / "claims.json")
    return run_claim(next(claim for claim in claims if claim["claim_id"] == claim_id))


def test_approved_claim():
    result = decision_for("CLM-1001")
    assert result["decision"] == "Approve"
    assert result["approved_amount"] == 8600


def test_partial_claim():
    result = decision_for("CLM-1002")
    assert result["decision"] == "Partially Approve"
    assert result["deducted_amount"] == 2700


def test_rejected_claim():
    result = decision_for("CLM-1003")
    assert result["decision"] == "Reject"


def test_manual_review_claim():
    result = decision_for("CLM-1004")
    assert result["decision"] == "Manual Review"
    assert "MISSING_REQUIRED_RECEIPTS" in result["reason_codes"]


def test_duplicate_claim():
    result = decision_for("CLM-1005")
    assert result["decision"] == "Reject"
    assert "DUPLICATE_CLAIM" in result["reason_codes"]


if __name__ == "__main__":
    for name, func in sorted(globals().items()):
        if name.startswith("test_"):
            func()
    print("All workflow tests passed")

