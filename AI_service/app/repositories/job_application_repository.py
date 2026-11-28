from __future__ import annotations

from typing import Any

from supabase import Client


class JobApplicationRepository:
    """Persistence boundary for recruitment emails and their processing state."""

    def __init__(self, client: Client) -> None:
        self.client = client

    def get_by_gmail_id(self, gmail_message_id: str) -> dict[str, Any] | None:
        result = self.client.table("job_applications").select("*").eq(
            "gmail_message_id", gmail_message_id
        ).limit(1).execute()
        return result.data[0] if result.data else None

    def create(self, payload: dict[str, Any]) -> dict[str, Any]:
        return self.client.table("job_applications").insert(payload).execute().data[0]

    def update(self, application_id: str, fields: dict[str, Any]) -> dict[str, Any]:
        result = self.client.table("job_applications").update(fields).eq(
            "id", application_id
        ).execute()
        return result.data[0]

    def list_recent(self, limit: int = 100) -> list[dict[str, Any]]:
        result = self.client.table("job_applications").select("*").order(
            "received_at", desc=True
        ).limit(limit).execute()
        return result.data or []

    def get(self, application_id: str) -> dict[str, Any] | None:
        result = self.client.table("job_applications").select("*").eq(
            "id", application_id
        ).limit(1).execute()
        return result.data[0] if result.data else None
