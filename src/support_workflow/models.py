from __future__ import annotations

from dataclasses import asdict, dataclass, field
from enum import Enum
from typing import Any


class TicketStatus(str, Enum):
    NEW = "new"
    WAITING_APPROVAL = "waiting_approval"
    READY_TO_SEND = "ready_to_send"
    ESCALATED = "escalated"
    CLOSED = "closed"
    FAILED = "failed"


@dataclass
class Ticket:
    ticket_id: str
    customer: str
    subject: str
    body: str
    channel: str = "email"
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class WorkflowState:
    ticket: Ticket
    status: TicketStatus = TicketStatus.NEW
    category: str = "general"
    priority: str = "normal"
    confidence: float = 0.0
    risk_level: str = "low"
    knowledge: list[dict[str, str]] = field(default_factory=list)
    draft_reply: str = ""
    approval_action: str = ""
    approval_note: str = ""
    crm_status: str = "open"
    idempotency_key: str = ""
    error: str = ""
    provider: str = "offline"
    model: str = "rules"
    input_tokens: int = 0
    output_tokens: int = 0
    audit: list[dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["status"] = self.status.value
        return data

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "WorkflowState":
        return cls(
            ticket=Ticket(**data["ticket"]),
            status=TicketStatus(data["status"]),
            category=data.get("category", "general"),
            priority=data.get("priority", "normal"),
            confidence=data.get("confidence", 0.0),
            risk_level=data.get("risk_level", "low"),
            knowledge=data.get("knowledge", []),
            draft_reply=data.get("draft_reply", ""),
            approval_action=data.get("approval_action", ""),
            approval_note=data.get("approval_note", ""),
            crm_status=data.get("crm_status", "open"),
            idempotency_key=data.get("idempotency_key", ""),
            error=data.get("error", ""),
            provider=data.get("provider", "offline"),
            model=data.get("model", "rules"),
            input_tokens=data.get("input_tokens", 0),
            output_tokens=data.get("output_tokens", 0),
            audit=data.get("audit", []),
        )
