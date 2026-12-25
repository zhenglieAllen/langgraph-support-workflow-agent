# Architecture

## Graph contract

| Node | Responsibility | Side effects |
|---|---|---|
| intake | validate ticket | none |
| classify | category, priority, confidence | none |
| retrieve | policy evidence lookup | read-only tool |
| draft | customer reply draft | none |
| risk_gate | low/medium/high risk and approval pause | checkpoint |
| approval | approve/revise/reject/escalate | audit + idempotency claim |
| update_ticket | CRM-style status update | idempotent external write |

## Reliability controls

- **Checkpointing:** every pre-approval node saves state to SQLite.
- **Resume:** a new process can load a waiting ticket and continue approval.
- **Idempotency:** approval and CRM actions claim unique keys before side effects.
- **Audit:** each node records timestamp, duration, message, and estimated cost.
- **Failure state:** node exceptions are persisted instead of being silently lost.
- **Human control:** high-risk and low-confidence drafts never auto-send.

## LangGraph mapping

The current node functions intentionally match a future LangGraph `StateGraph`: each accepts `WorkflowState`, returns updated state, and has no hidden global state. The production adapter will replace the local runner and SQLite checkpointer with LangGraph execution and PostgreSQL persistence while preserving tests and evaluation scenarios.
