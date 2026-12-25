from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from fastapi.testclient import TestClient
from support_workflow.api import create_app
from support_workflow.langgraph_adapter import LangGraphSupportWorkflow
from support_workflow.models import Ticket, TicketStatus
from support_workflow.workflow import SupportWorkflow


class LangGraphApiTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.workflow = SupportWorkflow.from_path(Path(self.temp.name) / "workflows.db")
        self.client = TestClient(create_app(self.workflow))

    def tearDown(self) -> None:
        self.temp.cleanup()

    def test_index_serves_web_ui(self) -> None:
        response = self.client.get("/")
        self.assertEqual(response.status_code, 200)
        self.assertIn("Support Workflow Agent", response.text)
        self.assertIn("Run workflow", response.text)

    def test_langgraph_runtime_waits_for_approval(self) -> None:
        graph = LangGraphSupportWorkflow(self.workflow)
        state = graph.start(Ticket("lg-1", "Alex", "Refund", "I need a refund for a duplicate charge."))
        self.assertEqual(state.status, TicketStatus.WAITING_APPROVAL)
        self.assertEqual([event["node"] for event in state.audit], [
            "intake", "classify", "retrieve", "draft", "risk_gate"
        ])

    def test_api_ticket_lifecycle(self) -> None:
        created = self.client.post("/tickets", json={
            "ticket_id": "api-1",
            "customer": "Alex",
            "subject": "API rate limit",
            "body": "Our API integration receives HTTP 429 rate limit errors.",
        })
        self.assertEqual(created.status_code, 200)
        self.assertEqual(created.json()["status"], "waiting_approval")

        approved = self.client.post("/tickets/api-1/approval", json={"action": "approve"})
        self.assertEqual(approved.status_code, 200)
        self.assertEqual(approved.json()["status"], "ready_to_send")

        fetched = self.client.get("/tickets/api-1")
        self.assertEqual(fetched.json()["crm_status"], "ready_to_send")

    def test_api_not_found_and_evaluation(self) -> None:
        self.assertEqual(self.client.get("/tickets/missing").status_code, 404)
        response = self.client.get("/evaluation")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["total_scenarios"], 20)


if __name__ == "__main__":
    unittest.main()
