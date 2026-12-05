from __future__ import annotations

from typing import Any

from supabase import Client


class EmailCandidateRepository:
    """Persists the isolated email candidate/CV aggregate in five tables."""

    def __init__(self, client: Client) -> None:
        self.client = client

    def get_or_create_candidate(self, email: str) -> dict[str, Any]:
        normalized = email.strip().lower()
        found = self.client.table("candidate").select("*").ilike("email", normalized).limit(1).execute()
        if found.data:
            return found.data[0]
        return self.client.table("candidate").insert({"email": normalized}).execute().data[0]

    def get_cv_by_hash(self, file_hash: str) -> dict[str, Any] | None:
        result = self.client.table("candidate_cv").select("*").eq("file_hash", file_hash).limit(1).execute()
        return result.data[0] if result.data else None

    def next_cv_id(self) -> str:
        """Reserve the next human-readable CV ID before uploading its R2 object."""
        result = self.client.rpc("reserve_readable_id", {"table_key": "candidate_cv"}).execute()
        if not result.data:
            raise RuntimeError("Không thể cấp ID mới cho candidate_cv")
        return str(result.data)

    def next_version(self, candidate_id: str) -> int:
        result = self.client.table("candidate_cv").select("version").eq(
            "candidate_id", candidate_id
        ).order("version", desc=True).limit(1).execute()
        return int(result.data[0]["version"]) + 1 if result.data else 1

    def create_cv(self, payload: dict[str, Any]) -> dict[str, Any]:
        return self.client.table("candidate_cv").insert(payload).execute().data[0]

    def add_skills(self, id_cv: str, rows: list[dict[str, Any]]) -> None:
        payload = [{"id_cv": id_cv, **row} for row in rows if row.get("skill_name")]
        if payload:
            self.client.table("candidate_skill").insert(payload).execute()

    def add_education(self, id_cv: str, rows: list[dict[str, Any]]) -> None:
        payload = [{"id_cv": id_cv, **row} for row in rows if any(row.values())]
        if payload:
            self.client.table("candidate_education").insert(payload).execute()

    def add_experience(self, id_cv: str, rows: list[dict[str, Any]]) -> None:
        payload = [{"id_cv": id_cv, **row} for row in rows if any(row.values())]
        if payload:
            self.client.table("candidate_experience").insert(payload).execute()

    def list_cvs(self, limit: int = 100) -> list[dict[str, Any]]:
        result = self.client.table("candidate_cv").select(
            "id_cv,candidate_id,version,file_name,file_url,file_hash,upload_source,uploaded_at,candidate(email),candidate_skill(skill_name)"
        ).order("uploaded_at", desc=True).limit(limit).execute()
        return result.data or []

    def get_cv_file(self, id_cv: str) -> dict[str, Any] | None:
        result = (self.client.table("candidate_cv").select("id_cv,file_name,file_url")
                  .eq("id_cv", id_cv).limit(1).execute())
        return result.data[0] if result.data else None

    def get_cv_detail(self, id_cv: str) -> dict[str, Any] | None:
        result = self.client.table("candidate_cv").select("*,candidate(email)").eq("id_cv", id_cv).limit(1).execute()
        if not result.data:
            return None
        cv = result.data[0]
        cv["skills"] = self.client.table("candidate_skill").select("*").eq("id_cv", id_cv).execute().data or []
        cv["education"] = self.client.table("candidate_education").select("*").eq("id_cv", id_cv).execute().data or []
        cv["experience"] = self.client.table("candidate_experience").select("*").eq("id_cv", id_cv).execute().data or []
        return cv
