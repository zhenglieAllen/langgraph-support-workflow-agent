# LangGraph Support Workflow Agent

![Support Workflow Agent demo overview](docs/assets/demo-overview.png)

A human-in-the-loop support-ticket workflow that classifies tickets, retrieves policy evidence, drafts a reply, applies a risk gate, pauses for approval, updates a CRM-style system, and records a complete audit trail.

> Current status: LangGraph runtime, FastAPI service, and Web UI over an offline-first workflow core, with optional MiniMax Token Plan classification/drafting and mock tools. PostgreSQL checkpoints and real CRM adapters are the next production layer.

## Workflow

```text
intake
  → classify
  → retrieve knowledge
  → draft reply
  → risk gate
  → human approval / revise / reject / escalate
  → update ticket
  → ready to send or escalated
```

## Why this project exists

Business automation fails when an agent cannot pause, recover, explain its actions, or avoid duplicate side effects. This project demonstrates those production controls:

- explicit workflow state and node boundaries;
- SQLite checkpoints for pause/resume after restart;
- human approval for high-risk or low-confidence cases;
- idempotency keys for approval and CRM updates;
- audit events with node, timestamp, duration, and estimated cost;
- fixed scenario evaluation for category, risk gate, completion, takeover rate, latency, and cost.

## Quick start

Requires Python 3.11+.

```bash
cd langgraph-support-workflow-agent
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements-lock.txt
PYTHONPATH=src .venv/bin/python -m support_workflow.cli start \
  --ticket-id demo-1 \
  --customer Alex \
  --subject "Duplicate charge" \
  --body "I was charged twice and need a refund."

PYTHONPATH=src .venv/bin/python -m support_workflow.cli approve demo-1 approve
PYTHONPATH=src .venv/bin/python -m support_workflow.cli eval --output eval/report.json
PYTHONPATH=src .venv/bin/uvicorn support_workflow.api:app --reload --port 8001
.venv/bin/python -m pytest -q
```

Web UI: open `http://127.0.0.1:8001/`. API endpoints: `GET /health`, `POST /tickets`, `GET /tickets/{ticket_id}`, `POST /tickets/{ticket_id}/approval`, `GET /evaluation`, interactive docs at `/docs`. Recording guide: [docs/DEMO_SCRIPT.md](docs/DEMO_SCRIPT.md).

Docker files are included for deployment; run `docker compose up --build` on a machine with Docker.

The demo database is created at `data/workflows.db`. Delete it locally if you want to rerun the same ticket from scratch.

## Evaluation

The included dataset contains 20 scenarios covering billing, security, API, data export, account access, unknown requests, legal risk, approval, rejection, and escalation.

```bash
PYTHONPATH=src python3 -m support_workflow.cli eval --output eval/report.json
```

Results come from actual local execution with deterministic rules and mock tools. They do not claim hosted-LLM quality.

## Verification

- Offline tests: 12 passed.
- Fixed evaluation: 20 scenarios; category accuracy 100%, risk-gate accuracy 90%, completion rate 100%.
- Live MiniMax smoke: 2 hosted calls for classification and drafting; the duplicate-charge ticket was classified as billing/high risk and stopped at `waiting_approval` (217 input / 143 output tokens).
- Docker Compose: image build, container startup, `/health`, and Web UI verified on macOS.

CRM and notification integrations are replaceable mock adapters in this demo. Durable LangGraph checkpointing and real CRM adapters remain roadmap items.

## Project structure

```text
src/support_workflow/
  workflow.py    graph nodes, risk gate, approval, idempotency
  store.py       SQLite checkpoints and processed-action ledger
  tools.py       mock knowledge and CRM tools
  evaluation.py  scenario evaluation report
  cli.py         start, approve, show, and eval commands
eval/            20 fixed workflow scenarios
tests/           unit and acceptance tests
docs/            architecture notes
```

## Roadmap

- LangGraph `StateGraph` adapter with the same node contracts
- FastAPI service and approval Web UI
- PostgreSQL checkpoints and audit storage
- RAG Knowledge Assistant as the retrieval tool
- Hosted LLM classification/drafting with provider interfaces
- Real CRM/webhook adapters with retry and dead-letter handling
- Docker Compose deployment and recorded demo

## License

MIT License. See [LICENSE](LICENSE).

## MiniMax Token Plan

MiniMax is the configured hosted LLM provider (`MiniMax-M3.1-Flash` via the Anthropic-compatible endpoint). The default mode remains offline. To enable it locally:

```bash
cp .env.example .env
# Edit .env locally: set LLM_PROVIDER=minimax and fill ANTHROPIC_AUTH_TOKEN.
# Never commit .env or paste the real token into chat, issues, or logs.
```

The app reads allowlisted settings from the project-local `.env`; process environment variables take precedence. `ANTHROPIC_MODEL` wins over the `ANTHROPIC_DEFAULT_*_MODEL` fallbacks. A default cap of 200 hosted calls per process (`LLM_MAX_CALLS_PER_PROCESS`) protects subscription quota, and failures fall back to the offline implementation. Fixed evaluation endpoints/commands stay offline by design so they cannot consume quota accidentally.
