"""Two-call MiniMax smoke test for the workflow demo (classify + draft).

Usage after filling the project-local .env:
    PYTHONPATH=src .venv/bin/python scripts/minimax_smoke.py --confirm-live-call

Without --confirm-live-call this script exits before constructing a client.
It uses a temporary SQLite database and never prints the token.
"""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from support_workflow.llm import MiniMaxAnthropicClient  # noqa: E402
from support_workflow.models import Ticket  # noqa: E402
from support_workflow.store import WorkflowStore  # noqa: E402
from support_workflow.workflow import SupportWorkflow  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="MiniMax workflow smoke test (2 hosted calls)")
    parser.add_argument("--confirm-live-call", action="store_true")
    args = parser.parse_args()
    if not args.confirm_live_call:
        print("Refusing to call MiniMax without --confirm-live-call", file=sys.stderr)
        return 2

    client = MiniMaxAnthropicClient.from_env()
    if client is None:
        print("Set LLM_PROVIDER=minimax in the project-local .env first", file=sys.stderr)
        return 2

    with tempfile.TemporaryDirectory() as tmp:
        workflow = SupportWorkflow(
            WorkflowStore(Path(tmp) / "workflows.db"), llm_client=client
        )
        state = workflow.start(
            Ticket(
                "smoke-1",
                "Alex",
                "Duplicate charge",
                "I was charged twice and need a refund.",
            )
        )
    print(
        json.dumps(
            {
                "provider": state.provider,
                "model": state.model,
                "category": state.category,
                "risk_level": state.risk_level,
                "status": state.status.value,
                "input_tokens": state.input_tokens,
                "output_tokens": state.output_tokens,
                "hosted_calls": client.call_count,
            },
            indent=2,
        )
    )
    return 0 if state.provider == "minimax-token-plan" else 1


if __name__ == "__main__":
    raise SystemExit(main())
