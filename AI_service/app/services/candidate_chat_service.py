from __future__ import annotations

import hashlib
import hmac
import re
import secrets
import time
from typing import Any
from uuid import UUID

from app.services.conversation_service import ConversationService
from app.services.messenger_service import MessengerService
from app.utils.web_chat import WEB_SESSION_PREFIX, WebChatConflict, web_chat_turn


SESSION_AGE = 30 * 24 * 60 * 60


class CandidateChatService:
    def __init__(self, messenger: MessengerService, conversations: ConversationService, secret: str) -> None:
        self.messenger = messenger
        self.conversations = conversations
        self.secret = secret.encode("utf-8")

    def _sign(self, payload: str) -> str:
        return hmac.new(self.secret, ("candidate-chat:" + payload).encode("ascii"), "sha256").hexdigest()

    def new_token(self) -> str:
        payload = f"{secrets.token_urlsafe(32)}.{int(time.time()) + SESSION_AGE}"
        return f"{payload}.{self._sign(payload)}"

    def session_id(self, token: str | None) -> str | None:
        if not token or not re.fullmatch(r"[A-Za-z0-9_-]{43}\.[0-9]{1,12}\.[a-f0-9]{64}", token):
            return None
        nonce, expiry, signature = token.split(".")
        if int(expiry) <= time.time() or not hmac.compare_digest(signature, self._sign(f"{nonce}.{expiry}")):
            return None
        return WEB_SESSION_PREFIX + hashlib.sha256(nonce.encode("ascii")).hexdigest()

    def state(self, session_id: str | None) -> dict[str, Any]:
        state = self.messenger.state(session_id) if session_id else {}
        status = state.get("conversation_status")
        mode = status if status in {"closed", "handoff"} else state.get("mode", "agent")
        return {
            "mode": mode,
            "has_conversation": bool(state.get("conversation_id")),
            "consultant_name": (state.get("assignment") or {}).get("employee_name"),
            "messages": [
                {key: row.get(key) for key in ("id", "sender_type", "message", "created_at")}
                for row in state.get("messages", [])
            ],
        }

    def send(self, session_id: str, message: str, message_id: UUID) -> dict[str, Any]:
        if not message.strip():
            raise WebChatConflict("Bạn cần nhập nội dung tin nhắn.")
        with web_chat_turn(session_id):
            external_id = f"{session_id}:{message_id}"
            if self.messenger.has_external_message(external_id):
                return self.state(session_id)
            conversation = self.messenger.conversations.get_by_session(session_id)
            if conversation and conversation.get("status") == "closed":
                raise WebChatConflict("Cuộc trò chuyện đã được đóng.")
            try:
                self.messenger.send(session_id, message, external_message_id=external_id)
            except Exception as error:
                if not self.messenger.has_external_message(external_id):
                    raise
                self.messenger.failover_to_consultant(session_id, error, external_id)
            return self.state(session_id)

    def request_consultant(self, session_id: str) -> dict[str, Any]:
        with web_chat_turn(session_id):
            conversation = self.messenger.conversations.get_by_session(session_id)
            if not conversation or conversation.get("status") == "closed":
                raise WebChatConflict("Hãy bắt đầu cuộc trò chuyện trước khi yêu cầu tư vấn viên.")
            if not conversation.get("assigned_employee_id") and conversation.get("status") != "handoff":
                self.conversations.handoff_to_consultant(
                    conversation["id"], "candidate_requested", "Ứng viên yêu cầu trao đổi trực tiếp với tư vấn viên."
                )
            return self.state(session_id)
