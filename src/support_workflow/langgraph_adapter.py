from __future__ import annotations

import hashlib
from typing import Any, TypedDict

from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, START, StateGraph

from .models import Ticket, TicketStatus, WorkflowState
from .workflow import SupportWorkflow


class GraphState(TypedDict):
    workflow: dict[str, Any]


class LangGraphSupportWorkflow:
    """LangGraph runtime adapter over the framework-neutral workflow core."""

    def __init__(self, workflow: SupportWorkflow) -> None:
        self.workflow = workflow
        self.graph = self._build_graph()

    def start(self, ticket: Ticket) -> WorkflowState:
        existing = self.workflow.get(ticket.ticket_id)
        if existing:
            return existing
        state = WorkflowState(
            ticket=ticket,
            idempotency_key=hashlib.sha256(ticket.ticket_id.encode()).hexdigest()[:20],
        )
        result = self.graph.invoke(
            {"workflow": state.to_dict()},
            config={"configurable": {"thread_id": ticket.ticket_id}},
        )
        return WorkflowState.from_dict(result["workflow"])

    def _build_graph(self):
        builder = StateGraph(GraphState)
        for name in ("intake", "classify", "retrieve", "draft", "risk_gate"):
            builder.add_node(name, self._node(name))
        builder.add_edge(START, "intake")
        builder.add_conditional_edges("intake", self._next("classify"))
        builder.add_conditional_edges("classify", self._next("retrieve"))
        builder.add_conditional_edges("retrieve", self._next("draft"))
        builder.add_conditional_edges("draft", self._next("risk_gate"))
        builder.add_edge("risk_gate", END)
        return builder.compile(checkpointer=MemorySaver())

    def _node(self, name: str):
        def run(graph_state: GraphState) -> GraphState:
            state = WorkflowState.from_dict(graph_state["workflow"])
            result = self.workflow.run_preapproval_node(name, state)
            return {"workflow": result.to_dict()}

        return run

    @staticmethod
    def _next(next_node: str):
        def route(graph_state: GraphState) -> str:
            status = graph_state["workflow"]["status"]
            return END if status == TicketStatus.FAILED.value else next_node

        return route
