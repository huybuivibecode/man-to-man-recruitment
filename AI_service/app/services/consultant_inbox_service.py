from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from app.database.sync import synchronized_database_io
from app.repositories import CandidateRepository, ConversationRepository, EmployeeRepository
from app.services.facebook_messenger_service import FacebookMessengerService


CASE_STATUSES = {"contacting", "interview_scheduled", "interviewed", "closed"}


class ConsultantInboxService:
    def __init__(self, repository: ConversationRepository, employees: EmployeeRepository, candidates: CandidateRepository, facebook: FacebookMessengerService) -> None:
        self.repository = repository
        self.employees = employees
        self.candidates = candidates
        self.facebook = facebook

    @synchronized_database_io
    def list_open_handoffs(self, limit: int = 50) -> list[dict[str, Any]]:
        return self.repository.list_handoffs(limit)

    @synchronized_database_io
    def list_cases(self, limit: int = 100, employee_id: str | None = None) -> list[dict[str, Any]]:
        return self.repository.list_cases(limit, employee_id)

    @synchronized_database_io
    def list_employees(self) -> list[dict[str, Any]]:
        self.employees.ensure_demo_recruiters()
        return self.employees.list_active_recruiters()

    def create_employee(self, full_name: str) -> dict[str, Any]:
        return self.employees.create_demo_recruiter(full_name)

    @synchronized_database_io
    def get_conversation(self, conversation_id: str) -> dict[str, Any]:
        detail = self.repository.conversation_detail(conversation_id)
        snapshot = (detail.get("context") or {}).get("context_snapshot") or {}
        employee_id = detail["conversation"].get("assigned_employee_id")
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
        detail = self.repository.conversation_detail(conversation_id)
        current_id = detail["conversation"].get("assigned_employee_id")
        if current_id and current_id != employee_id:
            current = self.employees.get(current_id)
            raise ValueError(f"Case đang được {(current or {}).get('full_name', 'tư vấn viên khác')} tiếp nhận")
        snapshot = (detail.get("context") or {}).get("context_snapshot") or {}
        assignment = {
            "employee_id": employee_id,
            "employee_name": employee["full_name"],
            "accepted_at": datetime.now(timezone.utc).isoformat(),
        }
        self.repository.update_context(conversation_id, {"context_snapshot": {
            **snapshot, "assignment": assignment, "chat_mode": "consultant",
            "case_status": snapshot.get("case_status") or "contacting",
        }})
        self.repository.update_conversation(conversation_id, {
            "assigned_employee_id": employee_id, "assigned_at": assignment["accepted_at"],
            "chat_mode": "consultant", "status": "active",
        })
        self.repository.claim_handoff(conversation_id, employee_id)
        return {"status": "claimed", "assignment": assignment}

    @synchronized_database_io
    def update_case_status(self, conversation_id: str, case_status: str, employee_id: str, role: str) -> dict[str, str]:
        if case_status not in CASE_STATUSES:
            raise ValueError("Trạng thái case không hợp lệ")
        detail = self.repository.conversation_detail(conversation_id)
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
        detail = self.repository.conversation_detail(conversation_id)
        conversation = detail["conversation"]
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
        if recipient_id and not str(recipient_id).startswith("sim-") and recipient_id != "tester":
            self.facebook.send_text(str(recipient_id), clean_message)
        return {"status": "sent", "message": clean_message}
