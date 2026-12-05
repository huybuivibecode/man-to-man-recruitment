from __future__ import annotations

from datetime import datetime, timezone
from typing import TYPE_CHECKING, Any

from app.database.sync import synchronized_database_io
from app.repositories import CandidateRepository, ConversationRepository, EmployeeRepository
from app.utils.web_chat import is_web_chat

if TYPE_CHECKING:
    from app.agents import RecruitmentReActAgent
    from app.services.facebook_messenger_service import FacebookMessengerService


class MessengerService:
    def __init__(self, agent: "RecruitmentReActAgent", candidates: CandidateRepository, conversations: ConversationRepository, employees: EmployeeRepository, facebook: "FacebookMessengerService") -> None:
        self.agent = agent
        self.candidates = candidates
        self.conversations = conversations
        self.employees = employees
        self.facebook = facebook

    @synchronized_database_io
    def state(self, session_id: str) -> dict[str, Any]:
        detail = self.conversations.messenger_state_by_session(session_id)
        if not detail:
            return {"mode": "agent", "assignment": None, "case_status": "contacting", "markers": {}, "messages": []}
        snapshot = (detail.get("context") or {}).get("context_snapshot") or {}
        conversation = detail["conversation"]
        employee_id = conversation.get("assigned_employee_id")
        employee = self.employees.get(employee_id) if employee_id else None
        job_contexts = conversation.get("conversation_job_contexts") or []
        job = job_contexts[0].get("job_openings") if job_contexts else None
        return {
            "mode": conversation.get("chat_mode") or "agent",
            "conversation_status": conversation.get("status"),
            "assignment": ({
                "employee_id": employee_id,
                "employee_name": employee.get("full_name"),
                "accepted_at": conversation.get("assigned_at"),
            } if employee else None),
            "case_status": conversation.get("case_status") or "contacting",
            "platform": conversation.get("platform"),
            "customer": conversation.get("customers"),
            "job": job,
            "conversation_id": conversation["id"],
            "markers": snapshot.get("markers") or {},
            "messages": detail.get("messages") or [],
        }

    @synchronized_database_io
    def list_markers(self) -> list[dict[str, Any]]:
        return self.conversations.list_markers()

    @synchronized_database_io
    def update_markers(self, session_id: str, changes: dict[str, Any]) -> dict[str, Any]:
        customer = self.candidates.get_or_create_tester(session_id)
        conversation = self.conversations.get_or_create(customer["id"], session_id)
        context = self.conversations.get_context(conversation["id"])
        snapshot = context.get("context_snapshot") or {}
        current = snapshot.get("markers") or {}
        markers = {
            "starred": bool(current.get("starred", False)),
            "unread": bool(current.get("unread", False)),
            "priority": current.get("priority") or "normal",
            "follow_up_at": current.get("follow_up_at"),
            **changes,
            "updated_at": datetime.now(timezone.utc).isoformat(),
        }
        self.conversations.update_context(
            conversation["id"],
            {"context_snapshot": {**snapshot, "markers": markers}},
        )
        return {"session_id": session_id, "conversation_id": conversation["id"], "markers": markers}

    def has_external_message(self, external_message_id: str) -> bool:
        return self.conversations.external_message_exists(external_message_id)

    @synchronized_database_io
    def failover_to_consultant(
        self, session_id: str, error: Exception, external_message_id: str | None = None
    ) -> dict[str, Any]:
        customer = self.candidates.get_or_create_tester(session_id)
        conversation = self.conversations.get_or_create(customer["id"], session_id)
        context = self.conversations.get_context(conversation["id"])
        snapshot = context.get("context_snapshot") or {}
        if is_web_chat(session_id):
            snapshot = {key: value for key, value in snapshot.items() if key != "pending_user_message_id"}
        safe_error = str(error)[:2_000]
        summary = "AI Agent gặp lỗi trong khi xử lý tin nhắn. Cần tư vấn viên tiếp nhận."
        ticket = self.conversations.create_handoff(
            conversation["id"], "agent_runtime_error", summary
        )
        self.conversations.update_context(conversation["id"], {
            "context_snapshot": {
                **snapshot,
                "handoff": ticket,
                "last_action": "HANDOFF_TO_CONSULTANT",
                "agent_error": {
                    "message": safe_error,
                    "occurred_at": datetime.now(timezone.utc).isoformat(),
                    "external_message_id": external_message_id,
                },
            }
        })
        self.conversations.update_conversation(
            conversation["id"], {"status": "handoff", "chat_mode": "agent"}
        )
        notice = (
            "Xin lỗi bạn, hệ thống tư vấn tự động đang gặp lỗi. "
            "Mình đã chuyển cuộc trò chuyện đến nhân viên tư vấn để hỗ trợ bạn."
        )
        self.conversations.append_assistant_message(
            conversation["id"], notice,
            {"source": "agent-failover", "agent_error": safe_error, "handoff_id": ticket.get("id")},
        )
        return {
            "mode": "handoff", "reply": notice,
            "conversation_id": conversation["id"], "handoff": ticket, "error": safe_error,
        }

    def send(
        self, session_id: str, message: str, attachment: dict[str, Any] | None = None,
        external_message_id: str | None = None,
    ) -> dict[str, Any]:
        clean_message = message.strip()
        if not clean_message and not attachment:
            raise ValueError("Tin nhắn hoặc hình ảnh không được để trống")
        if attachment:
            data_url = str(attachment.get("data_url") or "")
            remote_url = str(attachment.get("url") or "")
            if data_url and (not data_url.startswith("data:image/") or len(data_url) > 1_500_000):
                raise ValueError("Ảnh không hợp lệ hoặc lớn hơn giới hạn 1 MB")
            if not data_url and not remote_url:
                raise ValueError("Tệp đính kèm không có dữ liệu hoặc URL")

        customer = self.candidates.get_or_create_tester(session_id)
        conversation = self.conversations.get_or_create(customer["id"], session_id)
        snapshot = self.conversations.get_context(conversation["id"]).get("context_snapshot") or {}
        mode = conversation.get("chat_mode") or "agent"
        web_chat = is_web_chat(session_id)
        display_message = clean_message or f"[Đã gửi hình ảnh: {attachment.get('name', 'image')}]"

        if external_message_id:
            existing_markers = snapshot.get("markers") or {}
            snapshot = {
                **snapshot,
                "markers": {
                    **existing_markers,
                    "unread": True,
                    "updated_at": datetime.now(timezone.utc).isoformat(),
                },
            }
            self.conversations.update_context(conversation["id"], {
                "context_snapshot": snapshot
            })

        if (mode == "consultant" and conversation.get("assigned_employee_id")) or (
            web_chat and conversation.get("status") == "handoff"
        ):
            metadata = {"attachment": attachment} if attachment else {}
            if web_chat:
                metadata["source"] = "web-chat"
            self.conversations.append_customer_message(
                conversation["id"], display_message, metadata, external_message_id
            )
            return {"mode": "consultant", "reply": None, "assignment": snapshot.get("assignment")}

        if external_message_id:
            source = "web-chat" if web_chat else "facebook"
            inbound = self.conversations.append_customer_message(
                conversation["id"], display_message,
                {"attachment": attachment, "source": source} if attachment else {"source": source},
                external_message_id,
            )
            self.conversations.update_context(conversation["id"], {
                "context_snapshot": {
                    **snapshot, "pending_user_message_id": str(inbound["id"])
                }
            })

        agent_input = clean_message
        if attachment:
            agent_input = (clean_message + "\n" if clean_message else "") + "[Khách hàng gửi kèm một hình ảnh.]"
        result = self.agent.run(agent_input, session_id)
        if attachment:
            self.conversations.attach_to_latest_customer_message(conversation["id"], attachment)
        return {
            "mode": "agent", "reply": result.answer,
            "selected_action": result.selected_action,
            "trace": [item.model_dump(mode="json") for item in result.tool_trace],
        }

    @synchronized_database_io
    def bulk_send(self, session_ids: list[str], message: str) -> dict[str, Any]:
        """Send one employee-authored message to many candidates independently."""
        clean_message = message.strip()
        if not clean_message:
            raise ValueError("Nội dung tin nhắn không được để trống")
        unique_ids = list(dict.fromkeys(item.strip() for item in session_ids if item.strip()))
        if not unique_ids:
            raise ValueError("Chưa chọn ứng viên nhận tin nhắn")
        if len(unique_ids) > 100:
            raise ValueError("Mỗi lần chỉ được gửi tối đa 100 ứng viên")

        campaign_id = f"bulk-{datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S%f')}"
        results: list[dict[str, Any]] = []
        for session_id in unique_ids:
            try:
                customer = self.candidates.get_or_create_tester(session_id)
                conversation = self.conversations.get_or_create(customer["id"], session_id)
                if not is_web_chat(session_id) and not session_id.startswith("sim-") and session_id != "tester":
                    # Facebook delivery must succeed before the local record is marked sent.
                    self.facebook.send_text(session_id, clean_message)
                self.conversations.append_employee_message(
                    conversation["id"],
                    clean_message,
                    {
                        "source": "bulk-candidate-message",
                        "campaign_id": campaign_id,
                    },
                )
                results.append({"session_id": session_id, "status": "sent"})
            except Exception as error:
                results.append({"session_id": session_id, "status": "failed", "error": str(error)[:500]})
        sent = sum(item["status"] == "sent" for item in results)
        return {
            "campaign_id": campaign_id,
            "requested": len(unique_ids),
            "sent": sent,
            "failed": len(unique_ids) - sent,
            "results": results,
        }
