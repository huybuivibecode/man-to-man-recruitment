from __future__ import annotations

from typing import Any
from uuid import uuid4

from supabase import Client

from app.utils.web_chat import WEB_SESSION_PREFIX, is_web_chat


class CandidateRepository:
    def __init__(self, client: Client) -> None:
        self.client = client

    def get_or_create_tester(self, session_id: str) -> dict[str, Any]:
        result = (
            self.client.table("customers")
            .select("*")
            .eq("messenger_id", session_id)
            .limit(1)
            .execute()
        )
        if result.data:
            return result.data[0]
        full_name = "Khách Facebook"
        if is_web_chat(session_id):
            full_name = "Ứng viên web"
        elif session_id.startswith("sim-") or session_id == "tester":
            full_name = "tester"
        inserted = (
            self.client.table("customers")
            .insert({
                "full_name": full_name,
                "messenger_id": session_id,
                "status": "consulting",
            })
            .execute()
        )
        return inserted.data[0]

    def update(self, customer_id: str, fields: dict[str, Any]) -> None:
        if fields:
            self.client.table("customers").update(fields).eq("id", customer_id).execute()

    def get_or_create_by_email(self, email: str, fields: dict[str, Any]) -> dict[str, Any]:
        normalized = email.strip().lower()
        existing = (
            self.client.table("customers").select("*").ilike("email", normalized).limit(1).execute()
        )
        allowed = {
            key: value for key, value in fields.items()
            if key in {"full_name", "phone", "date_of_birth", "birth_year", "education_level", "preferred_company", "preferred_shift"}
            and value not in (None, "", [])
        }
        if existing.data:
            row = existing.data[0]
            updates = {key: value for key, value in allowed.items() if not row.get(key)}
            if updates:
                result = self.client.table("customers").update(updates).eq("id", row["id"]).execute()
                return result.data[0]
            return row
        payload = {"email": normalized, "status": "new", **allowed}
        return self.client.table("customers").insert(payload).execute().data[0]

    def create_simulated(self, fields: dict[str, Any]) -> dict[str, Any]:
        session_id = f"sim-{uuid4()}"
        payload = {
            "full_name": fields.get("full_name") or "Người dùng giả lập",
            "phone": fields.get("phone") or None,
            "email": fields.get("email") or None,
            "preferred_company": fields.get("preferred_company") or None,
            "messenger_id": session_id,
            "status": "consulting",
        }
        return self.client.table("customers").insert(payload).execute().data[0]

    def list_simulated(self, limit: int = 100, *, include_web: bool = True) -> list[dict[str, Any]]:
        query = (
            self.client.table("customers")
            .select("id,full_name,phone,email,messenger_id,preferred_company,status,created_at")
            .filter("messenger_id", "not.is", "null")
        )
        if not include_web:
            query = query.not_.like("messenger_id", f"{WEB_SESSION_PREFIX}%")
        result = query.order("created_at", desc=True).limit(limit).execute()
        return result.data or []

    def list_chat_candidates(self, limit: int) -> list[dict[str, Any]]:
        result = (
            self.client.table("customers")
            .select(
                "id,full_name,phone,email,messenger_id,preferred_company,status,created_at,"
                "conversations!inner(id,messages!inner(id))"
            )
            .eq("conversations.messages.sender_type", "customer")
            .order("updated_at", desc=True, foreign_table="conversations")
            .limit(1, foreign_table="conversations.messages")
            .limit(1, foreign_table="conversations")
            .order("created_at", desc=True)
            .limit(limit)
            .execute()
        )
        return [
            {"conversation_id": row["conversations"][0]["id"],
             **{key: value for key, value in row.items() if key != "conversations"}}
            for row in result.data or []
        ]
