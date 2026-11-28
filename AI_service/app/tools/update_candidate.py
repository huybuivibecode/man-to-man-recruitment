from typing import Any

from app.services import CandidateService
from app.tools.base import AgentRuntimeContext, BaseTool
from app.utils.interview_time import merge_availability_notes


class UpdateCandidateTool(BaseTool):
    name = "update_candidate"
    description = "Lưu các trường hồ sơ mà khách hàng đã cung cấp rõ ràng."
    parameters = {
        "type": "object",
        "properties": {"fields": {"type": "object"}},
        "required": ["fields"],
        "additionalProperties": False,
    }

    def __init__(self, service: CandidateService) -> None:
        self.service = service

    def execute(
        self,
        context: AgentRuntimeContext,
        fields: dict[str, Any],
        **arguments: Any,
    ) -> dict[str, Any]:
        if not context.candidate:
            raise RuntimeError("Call load_candidate before update_candidate")
        if "interview_availability_note" in fields:
            fields = dict(fields)
            fields["interview_availability_note"] = merge_availability_notes(
                context.candidate.candidate_profile.get("interview_availability_note"),
                fields.get("interview_availability_note"),
            )
        updated = self.service.update_profile(
            context.candidate.customer_id, fields, context.candidate.conversation_id
        )
        context.candidate.candidate_profile.update(updated)
        return {"updated": updated}
