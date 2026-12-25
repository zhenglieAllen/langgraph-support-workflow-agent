from __future__ import annotations

import argparse
import json
from pathlib import Path

from .evaluation import evaluate
from .models import Ticket
from .workflow import SupportWorkflow

ROOT = Path(__file__).resolve().parents[2]


def main() -> None:
    parser = argparse.ArgumentParser(description="LangGraph Support Workflow Agent")
    parser.add_argument("--db", type=Path, default=ROOT / "data" / "workflows.db")
    subparsers = parser.add_subparsers(dest="command", required=True)

    start = subparsers.add_parser("start")
    start.add_argument("--ticket-id", required=True)
    start.add_argument("--customer", required=True)
    start.add_argument("--subject", required=True)
    start.add_argument("--body", required=True)

    approve = subparsers.add_parser("approve")
    approve.add_argument("ticket_id")
    approve.add_argument("action", choices=["approve", "revise", "reject", "escalate"])
    approve.add_argument("--note", default="")
    approve.add_argument("--revised-reply", default="")

    show = subparsers.add_parser("show")
    show.add_argument("ticket_id")

    eval_parser = subparsers.add_parser("eval")
    eval_parser.add_argument("--dataset", type=Path, default=ROOT / "eval" / "scenarios.json")
    eval_parser.add_argument("--output", type=Path)

    args = parser.parse_args()
    if args.command == "eval":
        payload = json.dumps(evaluate(args.dataset).to_dict(), indent=2, ensure_ascii=False)
        print(payload)
        if args.output:
            args.output.parent.mkdir(parents=True, exist_ok=True)
            args.output.write_text(payload + "\n", encoding="utf-8")
        return

    workflow = SupportWorkflow.from_path(args.db)
    if args.command == "start":
        state = workflow.start(Ticket(args.ticket_id, args.customer, args.subject, args.body))
    elif args.command == "approve":
        state = workflow.approve(args.ticket_id, args.action, args.note, args.revised_reply)
    else:
        state = workflow.get(args.ticket_id)
        if state is None:
            raise SystemExit(f"Unknown ticket: {args.ticket_id}")
    print(json.dumps(state.to_dict(), indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
