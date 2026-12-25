from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from support_workflow.evaluation import evaluate
from support_workflow.llm import LlmResult, MiniMaxAnthropicClient
from support_workflow.models import Ticket
from support_workflow.store import WorkflowStore
from support_workflow.workflow import SupportWorkflow


class FakeLlm:
    provider = "minimax-token-plan"
    model = "MiniMax-M3.1-Flash"

    def complete(self, **kwargs) -> LlmResult:
        if "Classify support tickets" in kwargs["system"]:
            return LlmResult(
                '{"category":"billing","priority":"high","confidence":0.91}',
                self.provider,
                self.model,
                80,
                20,
            )
        return LlmResult(
            "Hi Alex, a human reviewer will check the duplicate charge before any refund is issued.",
            self.provider,
            self.model,
            120,
            30,
        )


class WorkflowLlmTests(unittest.TestCase):
    def test_minimax_classification_and_draft_with_usage(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            workflow = SupportWorkflow(
                WorkflowStore(Path(tmp) / "workflows.db"), llm_client=FakeLlm()
            )
            state = workflow.start(
                Ticket("t-llm", "Alex", "Duplicate charge", "I was charged twice and need a refund.")
            )
            self.assertEqual(state.category, "billing")
            self.assertEqual(state.priority, "high")
            self.assertEqual(state.risk_level, "high")
            self.assertEqual(state.provider, "minimax-token-plan")
            self.assertEqual(state.model, "MiniMax-M3.1-Flash")
            self.assertEqual(state.input_tokens, 200)
            self.assertEqual(state.output_tokens, 50)
            self.assertIn("human reviewer", state.draft_reply)

    def test_from_env_rejects_placeholder_and_uses_default_model(self) -> None:
        with self.assertRaises(ValueError):
            MiniMaxAnthropicClient.from_env(
                {"LLM_PROVIDER": "minimax", "ANTHROPIC_AUTH_TOKEN": "sk-cp-xxxxxxxxx"}
            )
        client = MiniMaxAnthropicClient.from_env(
            {
                "LLM_PROVIDER": "minimax",
                "ANTHROPIC_AUTH_TOKEN": "local-test-token",
                "ANTHROPIC_DEFAULT_HAIKU_MODEL": "MiniMax-M3.1-Flash",
            }
        )
        self.assertIsNotNone(client)
        self.assertEqual(client.model, "MiniMax-M3.1-Flash")

    def test_evaluation_stays_offline_even_when_minimax_env_present(self) -> None:
        scenarios = Path(__file__).resolve().parents[1] / "eval" / "scenarios.json"
        with patch.dict(
            os.environ,
            {"LLM_PROVIDER": "minimax", "ANTHROPIC_AUTH_TOKEN": "sk-cp-xxxxxxxxx"},
            clear=False,
        ):
            report = evaluate(scenarios)
        self.assertEqual(report.total_scenarios, 20)
        self.assertEqual(report.average_cost_usd, 0.0)


if __name__ == "__main__":
    unittest.main()
