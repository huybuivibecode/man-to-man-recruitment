from typing import Any

from app.services import KnowledgeService
from app.tools.base import AgentRuntimeContext, BaseTool


class RetrieveKnowledgeTool(BaseTool):
    name = "retrieve_knowledge"
    description = "Truy xuất thông tin tuyển dụng có nguồn từ vector database."
    parameters = {
        "type": "object",
        "properties": {
            "query": {"type": "string"},
            "company": {"type": ["string", "null"]},
            "company_id": {"type": ["string", "null"]},
            "job_opening_id": {"type": ["string", "null"]},
            "top_k": {"type": "integer", "minimum": 1, "maximum": 8},
        },
        "required": ["query"],
        "additionalProperties": False,
    }

    def __init__(self, service: KnowledgeService) -> None:
        self.service = service

    def execute(
        self,
        context: AgentRuntimeContext,
        query: str,
        company: str | None = None,
        top_k: int = 5,
        company_id: str | None = None,
        job_opening_id: str | None = None,
        **arguments: Any,
    ) -> dict[str, Any]:
        active_company = company or (context.candidate.active_company if context.candidate else None)
        matches = self.service.search(
            query, active_company, top_k,
            company_id=company_id or (context.candidate.active_company_id if context.candidate else None),
            job_opening_id=job_opening_id or (context.candidate.active_job_opening_id if context.candidate else None),
        )
        data = [match.model_dump(mode="json") for match in matches]
        context.memory["last_knowledge"] = data
        return {"company": active_company, "matches": data}
