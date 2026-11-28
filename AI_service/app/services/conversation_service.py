from __future__ import annotations

from typing import Any

from app.models import ConsultationFlags
from app.repositories import ConversationRepository, RecruitmentRepository


class ConversationService:
    def __init__(self, repository: ConversationRepository, recruitment: RecruitmentRepository | None = None) -> None:
        self.repository = repository
        self.recruitment = recruitment

    def record_exchange(
        self,
        *,
        conversation_id: str,
        company: str | None,
        user_message: str,
        agent_message: str,
        informed_topics: list[str],
        action: str | None = None,
        source_ids: list[str] | None = None,
        process_trace: list[dict[str, Any]] | None = None,
        job_opening_id: str | None = None,
    ) -> dict[str, Any]:
        current = self.repository.get_context(conversation_id)
        snapshot = current.get("context_snapshot") or {}
        new_snapshot = {
            **snapshot,
            "active_company": company,
            "last_action": action,
            "last_source_ids": source_ids or [],
        }
        pending_user_message_id = new_snapshot.pop("pending_user_message_id", None)
        self.repository.update_context(conversation_id, {"context_snapshot": new_snapshot})
        company_flags = ConsultationFlags()
        if self.recruitment and job_opening_id:
            company_flags = ConsultationFlags.model_validate(
                self.recruitment.mark_topics(conversation_id, job_opening_id, informed_topics)
            )
        message_metadata = {
            "source": "python-react-agent",
            "source_ids": source_ids or [],
            "selected_action": action,
            "agent_trace": process_trace or [],
        }
        if pending_user_message_id:
            assistant = self.repository.append_assistant_message(
                conversation_id, agent_message, message_metadata
            )
            message_ids = {
                "user_message_id": str(pending_user_message_id),
                "assistant_message_id": str(assistant["id"]),
            }
        else:
            message_ids = self.repository.append_exchange(
                conversation_id, user_message, agent_message, message_metadata
            )
        reason_summary = None
        for step in process_trace or []:
            if step.get("name") == "reason_llm":
                reason_summary = (step.get("output") or {}).get("reason_summary")
                break
        self.repository.create_agent_run(
            conversation_id=conversation_id,
            user_message_id=message_ids.get("user_message_id"),
            assistant_message_id=message_ids.get("assistant_message_id"),
            selected_action=action,
            reason_summary=reason_summary,
            model=None,
            process_trace=process_trace or [],
        )
        return {"company": company, "consultation_flags": company_flags.model_dump()}

    def mark_interview_scheduled(
        self, conversation_id: str, scheduled_for: str, company: str | None,
        job_opening_id: str | None = None,
    ) -> dict[str, Any]:
        current = self.repository.get_context(conversation_id)
        snapshot = current.get("context_snapshot") or {}
        detail = self.repository.conversation_detail(conversation_id)
        scheduled_at = scheduled_for if "T" in scheduled_for else None
        availability_note = None if scheduled_at else scheduled_for
        schedule = self.repository.create_interview(
            conversation_id=conversation_id,
            customer_id=str(detail["conversation"]["customer_id"]),
            company=company,
            scheduled_at=scheduled_at,
            availability_note=availability_note,
            employee_id=detail["conversation"].get("assigned_employee_id"),
        )
        self.repository.update_context(
            conversation_id,
            {
                "context_snapshot": {**snapshot, "interview": schedule, "last_action": "SCHEDULE_INTERVIEW"},
            },
        )
        self.repository.update_conversation(conversation_id, {"case_status": "interview_scheduled"})
        if self.recruitment and job_opening_id:
            detail = self.repository.conversation_detail(conversation_id)
            self.recruitment.upsert_interest(
                str(detail["conversation"]["customer_id"]), job_opening_id, "interview_scheduled"
            )
        return schedule

    def handoff_to_consultant(
        self, conversation_id: str, reason: str, summary: str
    ) -> dict[str, Any]:
        current = self.repository.get_context(conversation_id)
        snapshot = current.get("context_snapshot") or {}
        ticket = self.repository.create_handoff(conversation_id, reason, summary)
        self.repository.update_context(
            conversation_id,
            {
                "context_snapshot": {**snapshot, "handoff": ticket, "last_action": "HANDOFF_TO_CONSULTANT"},
            },
        )
        self.repository.update_conversation(
            conversation_id, {"status": "handoff", "chat_mode": "agent"}
        )
        return ticket
