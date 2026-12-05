from __future__ import annotations

from typing import Any

from app.repositories import CandidateRepository, ConversationRepository


class TestUserService:
    def __init__(self, candidates: CandidateRepository, conversations: ConversationRepository) -> None:
        self.candidates = candidates
        self.conversations = conversations

    def create(self, fields: dict[str, Any]) -> dict[str, Any]:
        return self.candidates.create_simulated(fields)

    def list(self, *, include_web: bool = True) -> list[dict[str, Any]]:
        return self.candidates.list_simulated(include_web=include_web)

    def history(self, session_id: str) -> dict[str, Any]:
        detail = self.conversations.detail_by_session(session_id)
        return detail or {"conversation": None, "context": {}, "messages": []}
