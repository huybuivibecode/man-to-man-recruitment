from typing import Any

from app.services import EmailService
from app.tools.base import AgentRuntimeContext, BaseTool


class SendEmailTool(BaseTool):
    name = "send_email"
    description = "Gửi email đã được duyệt qua Gmail API. Chỉ gọi khi yêu cầu ghi rõ phải gửi."
    parameters = {
        "type": "object",
        "properties": {
            "recipient": {"type": "string"},
            "subject": {"type": "string"},
            "body": {"type": "string"},
        },
        "required": ["recipient", "subject", "body"],
    }

    def __init__(self, service: EmailService) -> None:
        self.service = service

    def execute(
        self,
        context: AgentRuntimeContext,
        recipient: str,
        subject: str,
        body: str,
        **arguments: Any,
    ) -> dict[str, Any]:
        return self.service.send(recipient, subject, body)
