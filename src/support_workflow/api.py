from __future__ import annotations

import os
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field

from .evaluation import evaluate
from .langgraph_adapter import LangGraphSupportWorkflow
from .models import Ticket
from .workflow import SupportWorkflow

ROOT = Path(__file__).resolve().parents[2]
DB_PATH = Path(os.getenv("WORKFLOW_DB_PATH", ROOT / "data" / "workflows.db"))
EVAL_PATH = Path(os.getenv("WORKFLOW_EVAL_PATH", ROOT / "eval" / "scenarios.json"))


class TicketRequest(BaseModel):
    ticket_id: str = Field(min_length=1, max_length=100)
    customer: str = Field(min_length=1, max_length=200)
    subject: str = Field(min_length=1, max_length=500)
    body: str = Field(min_length=1, max_length=10000)
    channel: str = "email"


class ApprovalRequest(BaseModel):
    action: Literal["approve", "revise", "reject", "escalate"]
    note: str = ""
    revised_reply: str = ""


def create_app(workflow: SupportWorkflow | None = None) -> FastAPI:
    core = workflow or SupportWorkflow.from_path(DB_PATH)
    graph = LangGraphSupportWorkflow(core)
    app = FastAPI(
        title="LangGraph Support Workflow Agent",
        version="0.2.0",
        description="Human-in-the-loop support workflow with checkpointing, approval, idempotency, and audit trails.",
    )

    @app.get("/", response_class=HTMLResponse)
    def index() -> str:
        return (Path(__file__).parent / "static" / "index.html").read_text(encoding="utf-8")

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok", "runtime": "langgraph", "mode": "minimax-token-plan" if core.llm_client else "offline", "model": core.llm_client.model if core.llm_client else "rules"}

    @app.post("/tickets")
    def create_ticket(request: TicketRequest) -> dict[str, object]:
        ticket = Ticket(
            ticket_id=request.ticket_id,
            customer=request.customer,
            subject=request.subject,
            body=request.body,
            channel=request.channel,
        )
        return graph.start(ticket).to_dict()

    @app.get("/tickets/{ticket_id}")
    def get_ticket(ticket_id: str) -> dict[str, object]:
        state = core.get(ticket_id)
        if state is None:
            raise HTTPException(status_code=404, detail="Ticket not found")
        return state.to_dict()

    @app.post("/tickets/{ticket_id}/approval")
    def approve_ticket(ticket_id: str, request: ApprovalRequest) -> dict[str, object]:
        try:
            return core.approve(
                ticket_id,
                request.action,
                note=request.note,
                revised_reply=request.revised_reply,
            ).to_dict()
        except KeyError as exc:
            raise HTTPException(status_code=404, detail="Ticket not found") from exc
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    @app.get("/evaluation")
    def evaluation() -> dict[str, object]:
        return evaluate(EVAL_PATH).to_dict()

    return app


app = create_app()
