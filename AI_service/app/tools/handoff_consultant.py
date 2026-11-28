from typing import Any

from app.services import ConversationService
from app.tools.base import AgentRuntimeContext, BaseTool


class HandoffToConsultantTool(BaseTool):
    name = "handoff_to_consultant"
    description = "Tạo yêu cầu chuyển hội thoại cho nhân viên tư vấn trên frontend."
    parameters = {
        "type": "object",
        "properties": {
            "reason": {"type": "string"},
            "summary": {"type": "string"},
        },
        "required": ["reason", "summary"],
        "additionalProperties": False,
    }

    def __init__(self, service: ConversationService) -> None:
        self.service = service

    def execute(
        self,
        context: AgentRuntimeContext,
        reason: str,
        summary: str,
        **arguments: Any,
    ) -> dict[str, Any]:
        if not context.candidate:
            raise RuntimeError("Call load_candidate before handoff_to_consultant")
        ticket = self.service.handoff_to_consultant(
            context.candidate.conversation_id, reason, summary
        )
        context.memory["handoff"] = ticket
        return ticket
