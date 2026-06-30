# Travel Reimbursement Approval Agent

Runnable prototype for the AI Developer Candidate Assignment. It evaluates employee travel reimbursement claims against mock policy context, receipt metadata, spend limits, duplicate history, and approval rules.

## Why LangGraph + LangChain

This solution uses a graph-based agent workflow because reimbursement approval is a controlled business process, not an open-ended chat. LangGraph is used when installed to orchestrate the workflow nodes. A small built-in fallback runner is included so the demo still works in offline/free-tier environments.

LangChain/OpenAI integration is optional. By default, the demo uses deterministic local reasoning so it can run without an API key. If `OPENAI_API_KEY` is set and LangChain packages are installed, the agent can use the LLM explanation path.

## Project Structure

```text
data/
  claims.json              sample reimbursement claims
  duplicate_history.json   mock previously submitted claims
  limits.json              limits and approval matrix
  policy.md                travel reimbursement policy
sample_outputs/
  decisions.json           generated sample decisions
streamlit_app.py           Streamlit frontend
src/travel_agent/
  config.py                .env loading and model configuration
  cli.py                   command-line entry point
  models.py                structured schemas and validation
  tools.py                 policy, receipt, limit, duplicate, approval tools
  workflow.py              LangGraph workflow and fallback runner
tests/
  test_workflow.py         smoke tests for core cases
```

## Setup

Python 3.10+ is recommended.

```bash
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
```

Create or edit `.env`:

```bash
OPENAI_API_KEY=
OPENAI_MODEL=gpt-4o-mini
USE_LLM=false
```

The prototype can also run with only the Python standard library:

```bash
python -m src.travel_agent.cli --claim-id CLM-1001
```

Optional LLM mode:

```bash
python -m src.travel_agent.cli --claim-id CLM-1001 --use-llm
```

In `--use-llm` mode, deterministic tools still make the reimbursement decision. LangChain/OpenAI is used only to rewrite the explanation from the validated facts, which avoids letting the model silently change amounts or policy outcomes.

## Run The Demo

Launch the Streamlit frontend:

```bash
streamlit run streamlit_app.py
```

Evaluate all sample claims:

```bash
python -m src.travel_agent.cli --all
```

Evaluate one claim:

```bash
python -m src.travel_agent.cli --claim-id CLM-1002
```

Write outputs:

```bash
python -m src.travel_agent.cli --all --output sample_outputs/decisions.json
```

Run tests:

```bash
python -m pytest
```

If `pytest` is not installed:

```bash
python tests/test_workflow.py
```

## Tool Usage

The agent uses these explicit tools:

- `policy_lookup`: retrieves relevant policy sections from `policy.md`.
- `receipt_completeness_check`: checks attachments, dates, and receipt amounts.
- `limit_checker`: applies category limits and computes deductions.
- `duplicate_detector`: compares against mock historical submissions.
- `approval_threshold_check`: determines manager/director/CFO routing.
- `output_validator`: guarantees consistent structured output.

## Decision Rules

- `Approve`: all required receipts are present, all items are eligible, no duplicate, no threshold issue.
- `Partially Approve`: eligible claim with policy-limit deductions.
- `Reject`: clearly non-reimbursable or duplicate claim.
- `Manual Review`: missing documents, unclear policy exception, mismatched receipt data, or approval exception.

## Assumptions And Limitations

- Policy, claims, and receipts are mock data only.
- The default demo uses deterministic reasoning for repeatability and free-tier execution.
- LLM usage is optional and currently limited to decision explanation support.
- Receipt parsing is mocked through metadata instead of OCR.
- Duplicate detection uses exact and near-exact metadata matching, not embeddings.
- A production version would add authentication, audit storage, real document extraction, human approval queues, and stronger policy retrieval.
