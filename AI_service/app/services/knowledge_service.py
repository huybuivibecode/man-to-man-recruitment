from __future__ import annotations

from app.config import Settings
from app.models import KnowledgeMatch
from app.repositories import KnowledgeRepository
from app.services.llm_service import LLMService


class KnowledgeService:
    def __init__(
        self,
        repository: KnowledgeRepository,
        llm: LLMService,
        settings: Settings,
    ) -> None:
        self.repository = repository
        self.llm = llm
        self.embedding_model = settings.gemini_embedding_model

    def search(
        self,
        query: str,
        company: str | None = None,
        top_k: int = 5,
        threshold: float = 0.2,
        company_id: str | None = None,
        job_opening_id: str | None = None,
    ) -> list[KnowledgeMatch]:
        vector = self.llm.embed(query, self.embedding_model, "RETRIEVAL_QUERY")
        rows = self.repository.similarity_search(
            vector, company, top_k, threshold,
            company_id=company_id, job_opening_id=job_opening_id,
        )
        return [
            KnowledgeMatch(
                source_id=str(row.get("chunk_id") or row.get("id") or "unknown"),
                content=str(row.get("chunk_content") or row.get("content") or ""),
                similarity=row.get("similarity"),
                company=row.get("company"),
                metadata=row.get("metadata") or {},
            )
            for row in rows
        ]
