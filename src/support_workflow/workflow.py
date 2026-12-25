from __future__ import annotations

import hashlib
import json
import logging
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

from .llm import MiniMaxAnthropicClient
from .models import Ticket, TicketStatus, WorkflowState
from .store import WorkflowStore
from .tools import MockCrmTool, MockKnowledgeTool

logger = logging.getLogger(__name__)
Node = Callable[[WorkflowState], WorkflowState]


class SupportWorkflow:
    """Explicit support-ticket graph with checkpointing and human approval.

    Node boundaries mirror the intended LangGraph implementation:
    intake -> classify -> retrieve -> draft -> risk_gate -> approval ->
    update_ticket -> close/escalate. Keeping the domain graph framework-neutral
    allows offline tests before LangGraph dependencies are installed.
    """

    def __init__(
        self,
        store: WorkflowStore,
        knowledge_tool: MockKnowledgeTool | None = None,
        crm_tool: MockCrmTool | None = None,
        llm_client: MiniMaxAnthropicClient | None = None,
    ) -> None:
        self.store = store
        self.knowledge_tool = knowledge_tool or MockKnowledgeTool()
        self.crm_tool = crm_tool or MockCrmTool()
        self.llm_client = llm_client

    @classmethod
    def from_path(cls, path: Path) -> "SupportWorkflow":
        return cls(WorkflowStore(path), llm_client=MiniMaxAnthropicClient.from_env())

    def start(self, ticket: Ticket) -> WorkflowState:
        existing = self.store.load(ticket.ticket_id)
        if existing:
            return existing
        state = WorkflowState(
            ticket=ticket,
            idempotency_key=hashlib.sha256(ticket.ticket_id.encode()).hexdigest()[:20],
        )
        for node in (self._intake, self._classify, self._retrieve, self._draft, self._risk_gate):
            state = self._run_node(node, state)
            self.store.save(state)
            if state.status == TicketStatus.FAILED:
                break
        return state

    def approve(
        self,
        ticket_id: str,
        action: str,
        note: str = "",
        revised_reply: str = "",
    ) -> WorkflowState:
        if action not in {"approve", "revise", "reject", "escalate"}:
            raise ValueError(f"Unsupported approval action: {action}")
        state = self.store.load(ticket_id)
        if state is None:
            raise KeyError(f"Unknown ticket: {ticket_id}")
        if state.status != TicketStatus.WAITING_APPROVAL:
            return state

        action_key = f"{state.idempotency_key}:{action}:{hashlib.sha256((note + revised_reply).encode()).hexdigest()[:12]}"
        if not self.store.claim_action(action_key, ticket_id, action):
            return state

        state.approval_action = action
        state.approval_note = note
        self._audit(state, "approval", f"Human action: {action}")
        if action == "revise" and revised_reply:
            state.draft_reply = revised_reply
        if action in {"reject", "escalate"}:
            state.status = TicketStatus.ESCALATED
            state.crm_status = "escalated"
            self._update_crm(state, "escalated")
            self.store.save(state)
            return state

        state = self._run_node(self._update_ticket, state)
        self.store.save(state)
        return state

    def get(self, ticket_id: str) -> WorkflowState | None:
        return self.store.load(ticket_id)

    def run_preapproval_node(self, name: str, state: WorkflowState) -> WorkflowState:
        """Run one graph node for framework adapters such as LangGraph."""
        nodes = {
            "intake": self._intake,
            "classify": self._classify,
            "retrieve": self._retrieve,
            "draft": self._draft,
            "risk_gate": self._risk_gate,
        }
        if name not in nodes:
            raise ValueError(f"Unsupported pre-approval node: {name}")
        result = self._run_node(nodes[name], state)
        self.store.save(result)
        return result

    def _run_node(self, node: Node, state: WorkflowState) -> WorkflowState:
        started = time.perf_counter()
        try:
            result = node(state)
            self._audit(result, node.__name__.lstrip("_"), "completed", started)
            return result
        except Exception as exc:  # Node boundary: persist a recoverable failure state.
            state.status = TicketStatus.FAILED
            state.error = str(exc)
            self._audit(state, node.__name__.lstrip("_"), f"failed: {exc}", started)
            logger.exception("workflow_node_failed ticket_id=%s node=%s", state.ticket.ticket_id, node.__name__)
            return state

    def _intake(self, state: WorkflowState) -> WorkflowState:
        if not state.ticket.subject.strip() or not state.ticket.body.strip():
            raise ValueError("Ticket subject and body are required")
        return state

    def _classify(self, state: WorkflowState) -> WorkflowState:
        text = f"{state.ticket.subject} {state.ticket.body}".lower()
        rules = [
            ("security", ["security", "breach", "unauthorized", "password", "mfa", "authentication"]),
            ("billing", ["refund", "charge", "invoice", "payment", "billing"]),
            ("api", ["api", "webhook", "429", "rate limit", "integration"]),
            ("data", ["export", "csv", "json", "download", "data"]),
            ("account", ["login", "account", "invite", "role", "workspace"]),
        ]
        scores = {category: sum(term in text for term in terms) for category, terms in rules}
        category, score = max(scores.items(), key=lambda item: item[1])
        state.category = category if score else "general"
        state.confidence = min(0.95, 0.45 + score * 0.18) if score else 0.35
        if any(term in text for term in ["urgent", "production down", "data loss", "security", "breach"]):
            state.priority = "critical"
        elif any(term in text for term in ["blocked", "cannot", "failed", "error"]):
            state.priority = "high"
        if self.llm_client is not None:
            try:
                result = self.llm_client.complete(
                    system="Classify support tickets. Return JSON only.",
                    user=(
                        "Return {\"category\": one of security|billing|api|data|account|general, "
                        "\"priority\": one of normal|high|critical, \"confidence\": number 0..1}.\n"
                        f"Subject: {state.ticket.subject}\nBody: {state.ticket.body}"
                    ),
                    max_tokens=500,
                    effort="low",
                )
                parsed = json.loads(result.text[result.text.find("{"):result.text.rfind("}") + 1])
                if parsed.get("category") in {"security", "billing", "api", "data", "account", "general"}:
                    state.category = parsed["category"]
                if parsed.get("priority") in {"normal", "high", "critical"}:
                    state.priority = parsed["priority"]
                state.confidence = max(0.0, min(1.0, float(parsed.get("confidence", state.confidence))))
                self._record_llm_usage(state, result)
            except Exception:
                logger.exception("workflow_llm_classify_failed; using rule fallback")
        return state

    def _retrieve(self, state: WorkflowState) -> WorkflowState:
        hits = self.knowledge_tool.search(f"{state.ticket.subject} {state.ticket.body}")
        state.knowledge = [
            {"source": hit.source, "section": hit.section, "text": hit.text} for hit in hits
        ]
        if not hits:
            state.confidence = min(state.confidence, 0.4)
        return state

    def _draft(self, state: WorkflowState) -> WorkflowState:
        if state.knowledge:
            evidence = state.knowledge[0]["text"]
            state.draft_reply = (
                f"Hi {state.ticket.customer}, thanks for contacting us. {evidence} "
                "Please let us know if this resolves the issue or if you need us to investigate further."
            )
        else:
            state.draft_reply = (
                f"Hi {state.ticket.customer}, thanks for contacting us. "
                "We need a support specialist to review this case before we can give a reliable answer."
            )
        if self.llm_client is not None:
            try:
                evidence = "\n".join(item["text"] for item in state.knowledge) or "No matching knowledge." 
                result = self.llm_client.complete(
                    system=(
                        "Draft a concise support reply using only the supplied evidence. "
                        "Do not promise refunds, account changes, or security outcomes. "
                        "A human will approve before sending."
                    ),
                    user=(
                        f"Customer: {state.ticket.customer}\nSubject: {state.ticket.subject}\n"
                        f"Message: {state.ticket.body}\nCategory: {state.category}\nEvidence: {evidence}"
                    ),
                    max_tokens=800,
                    effort="low",
                )
                state.draft_reply = result.text
                self._record_llm_usage(state, result)
            except Exception:
                logger.exception("workflow_llm_draft_failed; using template fallback")
        return state

    @staticmethod
    def _record_llm_usage(state: WorkflowState, result) -> None:
        state.provider = result.provider
        state.model = result.model
        state.input_tokens += result.input_tokens
        state.output_tokens += result.output_tokens

    def _risk_gate(self, state: WorkflowState) -> WorkflowState:
        text = f"{state.ticket.subject} {state.ticket.body}".lower()
        high_risk_terms = [
            "refund", "security", "breach", "password", "legal", "delete",
            "data loss", "mfa", "authentication",
        ]
        if state.priority == "critical" or any(term in text for term in high_risk_terms):
            state.risk_level = "high"
        elif (
            state.confidence < 0.65
            or not state.knowledge
            or any(term in text for term in ["login", "payment", "attachment"])
        ):
            state.risk_level = "medium"
        else:
            state.risk_level = "low"
        state.status = TicketStatus.WAITING_APPROVAL
        return state

    def _update_ticket(self, state: WorkflowState) -> WorkflowState:
        self._update_crm(state, "ready_to_send")
        state.crm_status = "ready_to_send"
        state.status = TicketStatus.READY_TO_SEND
        return state

    def _update_crm(self, state: WorkflowState, status: str) -> None:
        key = f"{state.idempotency_key}:crm:{status}"
        if self.store.claim_action(key, state.ticket.ticket_id, f"crm:{status}"):
            self.crm_tool.update_status(state.ticket.ticket_id, status)

    @staticmethod
    def _audit(
        state: WorkflowState,
        node: str,
        message: str,
        started: float | None = None,
    ) -> None:
        state.audit.append(
            {
                "node": node,
                "message": message,
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "duration_ms": round((time.perf_counter() - started) * 1000, 3) if started else 0.0,
                "estimated_cost_usd": 0.0,
            }
        )
