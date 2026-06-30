from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from .config import get_config
from .tools import load_json
from .workflow import DATA_DIR, run_claim


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Travel reimbursement approval agent")
    parser.add_argument("--claim-id", help="Evaluate one claim from data/claims.json")
    parser.add_argument("--claim-file", help="Evaluate one external claim JSON file")
    parser.add_argument("--all", action="store_true", help="Evaluate all sample claims")
    parser.add_argument("--output", help="Optional path to write JSON decisions")
    parser.add_argument("--use-llm", action="store_true", help="Reserved for optional LangChain LLM explanation mode")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    config = get_config()

    claims: list[dict[str, Any]]
    if args.claim_file:
        claims = [load_json(Path(args.claim_file))]
    else:
        sample_claims = load_json(DATA_DIR / "claims.json")
        if args.all:
            claims = sample_claims
        elif args.claim_id:
            matches = [claim for claim in sample_claims if claim["claim_id"] == args.claim_id]
            if not matches:
                raise SystemExit(f"Claim id not found: {args.claim_id}")
            claims = matches
        else:
            raise SystemExit("Use --all, --claim-id CLM-1001, or --claim-file path/to/claim.json")

    use_llm = args.use_llm or config.use_llm
    decisions = [run_claim(claim, use_llm=use_llm) for claim in claims]
    output: Any = decisions if len(decisions) > 1 else decisions[0]
    formatted = json.dumps(output, indent=2)
    print(formatted)

    if args.output:
        output_path = Path(args.output)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(formatted + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
