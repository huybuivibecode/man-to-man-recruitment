from typing import Any

from app.services import CandidateService
from app.tools.base import AgentRuntimeContext, BaseTool


class UpdateJobInterestTool(BaseTool):
    name = "update_job_interest"
    description = "Lưu trạng thái quan tâm của ứng viên đối với đúng công việc đang hoạt động."
    parameters = {
        "type": "object",
        "properties": {"status": {"type": "string"}},
        "required": ["status"],
        "additionalProperties": False,
    }

    def __init__(self, service: CandidateService) -> None:
        self.service = service

    def execute(self, context: AgentRuntimeContext, status: str, **arguments: Any) -> dict[str, Any]:
        if not context.candidate or not context.candidate.active_job_opening_id:
            raise RuntimeError("No active job opening for candidate interest")
        self.service.update_job_interest(
            context.candidate.customer_id, context.candidate.active_job_opening_id, status
        )
        return {"job_opening_id": context.candidate.active_job_opening_id, "status": status}
