from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class KnowledgeHit:
    source: str
    section: str
    text: str


class MockKnowledgeTool:
    """Deterministic knowledge tool; replace with the RAG service in production."""

    ARTICLES = [
        KnowledgeHit("support-policy.md", "Refunds", "Duplicate-charge refunds up to 100 USD can be approved by support; larger refunds need a support manager."),
        KnowledgeHit("support-policy.md", "Account access", "Verify the account owner's email before resetting multi-factor authentication. Never request passwords or one-time codes."),
        KnowledgeHit("product-guide.md", "API limits", "The standard API limit is 600 requests per minute per workspace. Respect Retry-After after HTTP 429."),
        KnowledgeHit("product-guide.md", "Data export", "Workspace admins can export projects and tickets as CSV or JSON."),
        KnowledgeHit("security-sop.md", "Incident handling", "Suspected security incidents must be reported immediately and evidence must be preserved."),
        KnowledgeHit("product-guide.md", "Automation rules", "Failed webhook calls retry three times with exponential backoff."),
    ]

    def search(self, query: str) -> list[KnowledgeHit]:
        terms = {term.strip(".,!?").lower() for term in query.split() if len(term) > 3}
        scored = []
        for article in self.ARTICLES:
            haystack = f"{article.section} {article.text}".lower()
            score = sum(term in haystack for term in terms)
            if score:
                scored.append((score, article))
        scored.sort(key=lambda item: item[0], reverse=True)
        return [article for _, article in scored[:3]]


class MockCrmTool:
    def __init__(self, fail_ticket_ids: set[str] | None = None) -> None:
        self.fail_ticket_ids = fail_ticket_ids or set()
        self.updates: list[tuple[str, str]] = []

    def update_status(self, ticket_id: str, status: str) -> None:
        if ticket_id in self.fail_ticket_ids:
            raise RuntimeError("CRM update failed")
        self.updates.append((ticket_id, status))
