from __future__ import annotations

import json
import statistics
import tempfile
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from .models import Ticket
from .store import WorkflowStore
from .workflow import SupportWorkflow


@dataclass(frozen=True)
class WorkflowEvaluation:
    total_scenarios: int
    category_accuracy: float
    risk_gate_accuracy: float
    completion_rate: float
    human_takeover_rate: float
    average_latency_ms: float
    average_cost_usd: float
    failures: list[dict[str, Any]]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def evaluate(dataset_path: Path) -> WorkflowEvaluation:
    cases = json.loads(dataset_path.read_text(encoding="utf-8"))
    failures: list[dict[str, Any]] = []
    category_hits = risk_hits = completed = takeover = 0
    latencies: list[float] = []

    with tempfile.TemporaryDirectory() as directory:
        # Deliberately do not use SupportWorkflow.from_path(): evaluation must
        # not consume MiniMax quota just because the API/CLI is configured.
        workflow = SupportWorkflow(WorkflowStore(Path(directory) / "workflows.db"))
        for case in cases:
            started = time.perf_counter()
            state = workflow.start(Ticket(**case["ticket"]))
            if case["expected_category"] == state.category:
                category_hits += 1
            else:
                failures.append({"id": case["id"], "reason": "category", "expected": case["expected_category"], "actual": state.category})
            if case["expected_risk"] == state.risk_level:
                risk_hits += 1
            else:
                failures.append({"id": case["id"], "reason": "risk", "expected": case["expected_risk"], "actual": state.risk_level})
            if state.risk_level != "low":
                takeover += 1
            final = workflow.approve(state.ticket.ticket_id, case["approval_action"])
            if final.status.value == case["expected_status"]:
                completed += 1
            else:
                failures.append({"id": case["id"], "reason": "status", "expected": case["expected_status"], "actual": final.status.value})
            latencies.append((time.perf_counter() - started) * 1000)

    total = len(cases)
    return WorkflowEvaluation(
        total_scenarios=total,
        category_accuracy=category_hits / total if total else 0.0,
        risk_gate_accuracy=risk_hits / total if total else 0.0,
        completion_rate=completed / total if total else 0.0,
        human_takeover_rate=takeover / total if total else 0.0,
        average_latency_ms=statistics.mean(latencies) if latencies else 0.0,
        average_cost_usd=0.0,
        failures=failures,
    )
