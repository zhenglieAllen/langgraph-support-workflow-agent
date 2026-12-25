# Demo recording script — LangGraph Support Workflow Agent

Target length: 2–3 minutes. Record at 1440×900 or 1920×1080, browser zoom 100%.

## Setup

```bash
cd langgraph-support-workflow-agent
PYTHONPATH=src .venv/bin/uvicorn support_workflow.api:app --reload --port 8001
```

Open `http://127.0.0.1:8001/`.

## Script

1. **Problem (0:00–0:20)**  
   “This is a human-in-the-loop support workflow agent built with LangGraph. It classifies tickets, retrieves policy evidence, drafts replies, and pauses before high-risk actions.”

2. **Run a high-risk ticket (0:20–0:55)**  
   Use the duplicate-charge refund example and click “Run workflow.”  
   Point out category, priority, risk level, confidence, draft reply, and waiting-approval status.

3. **Audit trail (0:55–1:20)**  
   Walk through intake, classify, retrieve, draft, and risk-gate audit events. Explain checkpointing and restart recovery.

4. **Human approval (1:20–1:50)**  
   Click “Approve.” Show the transition to `ready_to_send` and CRM status update. Mention idempotency protection against duplicate approvals and CRM writes.

5. **Escalation path (1:50–2:15)**  
   Create a suspected security-breach ticket and escalate it. Explain that high-risk cases never auto-send.

6. **Evaluation close (2:15–2:45)**  
   Show the 20-scenario evaluation snapshot: category accuracy, risk-gate accuracy, completion rate, and human takeover rate.

## Screenshot checklist

- Waiting-approval state with draft and audit trail
- Approved `ready_to_send` state
- Escalated security ticket
- Evaluation snapshot
- FastAPI `/docs` endpoint list
