from typing import Any

from app.services import ConversationService
from app.tools.base import AgentRuntimeContext, BaseTool


class RecordInteractionTool(BaseTool):
    name = "record_interaction"
    description = "Lưu câu hỏi, câu trả lời và cờ nội dung đã tư vấn theo từng công ty."
    parameters = {
        "type": "object",
        "properties": {
            "agent_message": {"type": "string"},
            "informed_topics": {"type": "array", "items": {"type": "string"}},
            "action": {"type": ["string", "null"]},
            "source_ids": {"type": "array", "items": {"type": "string"}},
            "process_trace": {"type": "array", "items": {"type": "object"}},
        },
        "required": ["agent_message", "informed_topics"],
        "additionalProperties": False,
    }

    def __init__(self, service: ConversationService) -> None:
        self.service = service

    def execute(
        self,
        context: AgentRuntimeContext,
        agent_message: str,
        informed_topics: list[str],
        action: str | None = None,
        source_ids: list[str] | None = None,
        process_trace: list[dict[str, Any]] | None = None,
        **arguments: Any,
    ) -> dict[str, Any]:
        if not context.candidate:
            raise RuntimeError("Call load_candidate before record_interaction")
        result = self.service.record_exchange(
            conversation_id=context.candidate.conversation_id,
            company=context.candidate.active_company,
            user_message=context.user_message,
            agent_message=agent_message,
            informed_topics=informed_topics,
            action=action,
            source_ids=source_ids,
            process_trace=process_trace,
            job_opening_id=context.candidate.active_job_opening_id,
        )
        context.memory["recorded_answer"] = agent_message
        return result
