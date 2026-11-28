from typing import Any

from app.services import EmailService
from app.tools.base import AgentRuntimeContext, BaseTool


class ReadUnreadEmailTool(BaseTool):
    name = "read_unread_email"
    description = "Đọc metadata và đoạn trích của email chưa đọc từ Gmail."
    parameters = {
        "type": "object",
        "properties": {"max_results": {"type": "integer", "minimum": 1, "maximum": 20}},
        "additionalProperties": False,
    }

    def __init__(self, service: EmailService) -> None:
        self.service = service

    def execute(
        self,
        context: AgentRuntimeContext,
        max_results: int = 10,
        **arguments: Any,
    ) -> dict[str, Any]:
        return {"messages": self.service.list_unread(max_results)}
