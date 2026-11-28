from typing import Any

from app.services import CandidateService, ConversationService
from app.tools.base import AgentRuntimeContext, BaseTool


class ScheduleInterviewTool(BaseTool):
    name = "schedule_interview"
    description = "Ghi nhận lịch phỏng vấn sau khi ứng viên đã cung cấp đủ thông tin."
    parameters = {
        "type": "object",
        "properties": {"scheduled_for": {"type": "string"}},
        "required": ["scheduled_for"],
        "additionalProperties": False,
    }

    def __init__(self, candidates: CandidateService, conversations: ConversationService) -> None:
        self.candidates = candidates
        self.conversations = conversations

    def execute(
        self, context: AgentRuntimeContext, scheduled_for: str, **arguments: Any
    ) -> dict[str, Any]:
        if not context.candidate:
            raise RuntimeError("Call load_candidate before schedule_interview")
        profile = context.candidate.candidate_profile
        required = ("full_name", "phone", "education_level")
        missing = [field for field in required if not profile.get(field)]
        if not context.candidate.active_job_opening_id and not profile.get("preferred_company"):
            missing.insert(0, "job_opening")
        if not (profile.get("date_of_birth") or profile.get("birth_year")):
            missing.append("date_of_birth_or_birth_year")
        if not scheduled_for:
            missing.append("interview_availability")
        if missing:
            raise ValueError("Missing interview information: " + ", ".join(missing))
        schedule = self.conversations.mark_interview_scheduled(
            context.candidate.conversation_id,
            scheduled_for,
            context.candidate.active_company,
            context.candidate.active_job_opening_id,
        )
        self.candidates.mark_interviewed(context.candidate.customer_id)
        context.memory["interview"] = schedule
        return schedule
