from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from support_workflow.evaluation import evaluate
from support_workflow.models import Ticket, TicketStatus
from support_workflow.store import WorkflowStore
from support_workflow.tools import MockCrmTool
from support_workflow.workflow import SupportWorkflow


class SupportWorkflowTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.db = Path(self.temp.name) / "workflows.db"
        self.crm = MockCrmTool()
        self.workflow = SupportWorkflow(WorkflowStore(self.db), crm_tool=self.crm)

    def tearDown(self) -> None:
        self.temp.cleanup()

    def test_high_risk_ticket_waits_for_approval(self) -> None:
        state = self.workflow.start(Ticket("t1", "Alex", "Refund", "I need a refund for a duplicate charge."))
        self.assertEqual(state.status, TicketStatus.WAITING_APPROVAL)
        self.assertEqual(state.risk_level, "high")
        self.assertTrue(state.draft_reply)
        self.assertTrue(state.audit)

    def test_approval_resumes_after_restart(self) -> None:
        self.workflow.start(Ticket("t2", "Alex", "API limit", "Our API receives HTTP 429 rate limit errors."))
        restarted = SupportWorkflow(WorkflowStore(self.db), crm_tool=self.crm)
        final = restarted.approve("t2", "approve")
        self.assertEqual(final.status, TicketStatus.READY_TO_SEND)
        self.assertEqual(final.crm_status, "ready_to_send")

    def test_duplicate_approval_is_idempotent(self) -> None:
        self.workflow.start(Ticket("t3", "Alex", "Export", "How can I export tickets as CSV?"))
        first = self.workflow.approve("t3", "approve")
        second = self.workflow.approve("t3", "approve")
        self.assertEqual(first.status, second.status)
        self.assertEqual(self.crm.updates.count(("t3", "ready_to_send")), 1)

    def test_rejection_escalates(self) -> None:
        self.workflow.start(Ticket("t4", "Alex", "Unknown", "Can it translate notes into music?"))
        final = self.workflow.approve("t4", "reject", note="Needs specialist")
        self.assertEqual(final.status, TicketStatus.ESCALATED)
        self.assertEqual(final.crm_status, "escalated")

    def test_evaluation_scenarios(self) -> None:
        report = evaluate(ROOT / "eval" / "scenarios.json")
        self.assertEqual(report.total_scenarios, 20)
        self.assertGreaterEqual(report.category_accuracy, 0.8)
        self.assertGreaterEqual(report.completion_rate, 0.95)


if __name__ == "__main__":
    unittest.main()
