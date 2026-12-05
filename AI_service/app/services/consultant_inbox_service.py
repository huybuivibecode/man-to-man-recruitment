from __future__ import annotations

from contextlib import nullcontext
from datetime import datetime, timezone
from typing import Any

from app.database.sync import synchronized_database_io
from app.models import ConsultationFlags
from app.repositories import CandidateRepository, ConversationRepository, EmployeeRepository, RecruitmentRepository
from app.services.facebook_messenger_service import FacebookMessengerService
from app.utils.web_chat import is_web_chat, web_chat_turn


CASE_STATUSES = {"contacting", "interview_scheduled", "interviewed", "closed"}


class ConsultantInboxService:
    def __init__(self, repository: ConversationRepository, employees: EmployeeRepository,
                 candidates: CandidateRepository, facebook: FacebookMessengerService,
                 recruitment: RecruitmentRepository | None = None) -> None:
        self.repository = repository
        self.employees = employees
        self.candidates = candidates
        self.facebook = facebook
        self.recruitment = recruitment

    @synchronized_database_io
    def list_open_handoffs(self, limit: int = 50) -> list[dict[str, Any]]:
        waiting = {
            item["id"]: item for item in self.repository.list_handoffs(limit)
            if item.get("id") and not item.get("assigned_employee_id") and item.get("status") != "closed"
        }
        for item in self.repository.list_waiting_web_chats(limit):
            waiting[item["id"]] = {**waiting.get(item["id"], {}), **item}
        return sorted(
            waiting.values(),
            key=lambda item: (bool(item.get("handoff")), item.get("last_message_at") or item.get("updated_at") or ""),
            reverse=True,
        )[:limit]

    @synchronized_database_io
    def list_cases(self, limit: int = 100, employee_id: str | None = None) -> list[dict[str, Any]]:
        return self.repository.list_cases(limit, employee_id)

    @synchronized_database_io
    def list_chat_candidates(self, limit: int) -> list[dict[str, Any]]:
        return self.candidates.list_chat_candidates(limit)

    @synchronized_database_io
    def interview_calendar(self, limit: int, offset: int) -> dict[str, Any]:
        appointments = self.repository.list_scheduled_interviews(limit + 1, offset)
        items = [
            {
                "id": row["id"], "conversation_id": row["conversation_id"],
                "scheduled_at": row["scheduled_at"], "availability_note": row["availability_note"],
                "company": row["company"], "candidate_name": row["customers"]["full_name"],
                "session_id": row["customers"]["messenger_id"],
            }
            for row in appointments[:limit]
        ]
        pending = []
        if offset == 0:
            pending = [
                {
                    "id": row["id"], "conversation_id": row["id"],
                    "candidate_name": row["customers"]["full_name"],
                    "session_id": row["customers"]["messenger_id"],
                    "company": row["customers"]["preferred_company"],
                }
                for row in self.repository.list_cases_without_interview_details(limit)
            ]
        return {"items": items, "pending": pending, "has_more": len(appointments) > limit}

    @synchronized_database_io
    def list_employees(self) -> list[dict[str, Any]]:
        self.employees.ensure_demo_recruiters()
        return self.employees.list_active_recruiters()

    def create_employee(self, full_name: str) -> dict[str, Any]:
        return self.employees.create_demo_recruiter(full_name)

    @synchronized_database_io
    def get_conversation(self, conversation_id: str) -> dict[str, Any]:
        detail = self.repository.conversation_detail(conversation_id, include_agent_runs=False)
        snapshot = (detail.get("context") or {}).get("context_snapshot") or {}
        conversation = detail["conversation"]
        employee_id = conversation.get("assigned_employee_id")
        if is_web_chat(conversation.get("external_conversation_id")):
            conversation["platform"] = "web"
        contexts = self.recruitment.list_conversation_contexts(conversation_id) if self.recruitment else []
        active = next((context for context in contexts if context.get("is_active")), {})
        job = active.get("job_openings") or {}
        company = job.get("companies") or {}
        location = job.get("recruitment_locations") or {}
        detail["consultation_progress"] = {
            "last_action": snapshot.get("last_action"),
            "company": company.get("company_name") or snapshot.get("active_company"),
            "job_title": job.get("job_title"),
            "city": location.get("city"),
            "topics": ConsultationFlags.model_validate(active).model_dump() if active else None,
        }
        detail["assigned_employee"] = self.employees.get(employee_id) if employee_id else None
        detail["chat_mode"] = detail["conversation"].get("chat_mode") or "agent"
        detail["case_status"] = detail["conversation"].get("case_status") or "contacting"
        detail["agent_error"] = snapshot.get("agent_error")
        return detail

    @synchronized_database_io
    def claim(self, conversation_id: str, employee_id: str) -> dict[str, Any]:
        employee = self.employees.get(employee_id)
        if not employee:
            raise LookupError("Không tìm thấy tư vấn viên")
        detail = self.repository.conversation_detail(conversation_id, include_agent_runs=False)
        conversation = detail["conversation"]
        session_id = conversation.get("external_conversation_id")
        with web_chat_turn(session_id) if is_web_chat(session_id) else nullcontext():
            return self._assign_conversation(conversation_id, detail, employee)

    def _assign_conversation(self, conversation_id: str, detail: dict[str, Any], employee: dict[str, Any]) -> dict[str, Any]:
        conversation = detail["conversation"]
        employee_id = employee["id"]
        current_id = conversation.get("assigned_employee_id")
        if is_web_chat(conversation.get("external_conversation_id")) and conversation.get("status") == "closed":
            raise ValueError("Hội thoại đã đóng.")
        if current_id and current_id != employee_id:
            current = self.employees.get(current_id)
            raise ValueError(f"Case đang được {(current or {}).get('full_name', 'tư vấn viên khác')} tiếp nhận")
        snapshot = (detail.get("context") or {}).get("context_snapshot") or {}
        assignment = {
            "employee_id": employee_id,
            "employee_name": employee["full_name"],
            "accepted_at": conversation.get("assigned_at") or datetime.now(timezone.utc).isoformat(),
        }
        if not self.repository.claim_conversation(conversation, employee_id, assignment["accepted_at"]):
            raise ValueError("Case vừa được cập nhật. Hãy làm mới trước khi tiếp nhận.")
        self.repository.update_context(conversation_id, {"context_snapshot": {
            **snapshot, "assignment": assignment, "chat_mode": "consultant",
            "case_status": conversation.get("case_status") or "contacting",
        }})
        self.repository.claim_handoff(conversation_id, employee_id)
        return {"status": "claimed", "assignment": assignment}

    @synchronized_database_io
    def update_case_status(self, conversation_id: str, case_status: str, employee_id: str, role: str) -> dict[str, str]:
        if case_status not in CASE_STATUSES:
            raise ValueError("Trạng thái case không hợp lệ")
        detail = self.repository.conversation_detail(conversation_id, include_agent_runs=False)
        assigned_id = detail["conversation"].get("assigned_employee_id")
        if role != "admin" and assigned_id != employee_id:
            raise ValueError("Bạn chỉ được cập nhật case mình đang tiếp nhận")
        snapshot = (detail.get("context") or {}).get("context_snapshot") or {}
        self.repository.update_context(conversation_id, {
            "context_snapshot": {**snapshot, "case_status": case_status}
        })
        self.repository.update_conversation(
            conversation_id, {
                "case_status": case_status,
                "status": "closed" if case_status == "closed" else "active",
                "closed_at": datetime.now(timezone.utc).isoformat() if case_status == "closed" else None,
            }
        )
        mapped = {"contacting": "consulting", "interview_scheduled": "consulting", "interviewed": "interviewed"}
        if case_status in mapped:
            self.candidates.update(detail["conversation"]["customer_id"], {"status": mapped[case_status]})
        return {"status": "updated", "case_status": case_status}

    @synchronized_database_io
    def reply(self, conversation_id: str, message: str, employee_id: str, role: str) -> dict[str, str]:
        clean_message = message.strip()
        if not clean_message:
            raise ValueError("Reply must not be empty")
        detail = self.repository.conversation_detail(conversation_id, include_agent_runs=False)
        conversation = detail["conversation"]
        if is_web_chat(conversation.get("external_conversation_id")) and conversation.get("status") == "closed":
            raise ValueError("Hội thoại đã đóng.")
        if (conversation.get("chat_mode") or "agent") != "consultant":
            raise ValueError("Agent đang xử lý. Tư vấn viên phải nhấn Tiếp nhận trước khi gửi tin nhắn")
        if not conversation.get("assigned_employee_id"):
            raise ValueError("Cuộc trò chuyện chưa có tư vấn viên tiếp nhận")
        if role != "admin" and conversation.get("assigned_employee_id") != employee_id:
            raise ValueError("Bạn chỉ được nhắn trong case mình đang tiếp nhận")
        context = detail.get("context") or {}
        snapshot = context.get("context_snapshot") or {}
        handoff = {**(snapshot.get("handoff") or {}), "status": "answered"}
        self.repository.append_consultant_reply(conversation_id, clean_message)
        self.repository.update_context(
            conversation_id,
            {"context_snapshot": {**snapshot, "handoff": handoff, "chat_mode": "consultant"}},
        )
        self.repository.update_conversation(conversation_id, {"chat_mode": "consultant"})
        self.repository.resolve_handoff(conversation_id)
        customer = detail["conversation"].get("customers") or {}
        recipient_id = customer.get("messenger_id")
        if recipient_id and not is_web_chat(recipient_id) and not str(recipient_id).startswith("sim-") and recipient_id != "tester":
            self.facebook.send_text(str(recipient_id), clean_message)
        return {"status": "sent", "message": clean_message}
