from typing import Any

from app.services import CandidateService
from app.tools.base import AgentRuntimeContext, BaseTool


class LoadCandidateTool(BaseTool):
    name = "load_candidate"
    description = "Tải hồ sơ, lịch sử và trạng thái tư vấn theo đúng công ty đang được hỏi."
    parameters = {"type": "object", "properties": {}, "additionalProperties": False}

    def __init__(self, service: CandidateService) -> None:
        self.service = service

    def execute(self, context: AgentRuntimeContext, **arguments: Any) -> dict[str, Any]:
        candidate = self.service.load_context(context.session_id, context.user_message)
        context.candidate = candidate
        return candidate.model_dump(mode="json")
