from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Any

from supabase import Client

from app.database.sync import synchronized_database_io


class RecruitmentRepository:
    """Database access for multi-company recruitment context."""

    def __init__(self, client: Client) -> None:
        self.client = client

    @synchronized_database_io
    def list_companies(self) -> list[dict[str, Any]]:
        companies: list[dict[str, Any]] = []
        page_size = 200
        while True:
            offset = len(companies)
            page = (self.client.table("companies")
                    .select("id,company_code,company_name,short_name,status")
                    .order("company_name").order("id")
                    .range(offset, offset + page_size - 1).execute().data or [])
            companies.extend(page)
            if len(page) < page_size:
                return companies

    @synchronized_database_io
    def get_company(self, company_code: str) -> dict[str, Any] | None:
        rows = (self.client.table("companies").select("id,company_code,company_name,status")
                .eq("company_code", company_code).limit(1).execute().data or [])
        return rows[0] if rows else None

    def list_active_companies(self) -> list[dict[str, Any]]:
        result = (self.client.table("companies")
                  .select("id,company_code,company_name,short_name,job_openings(id,job_code,job_title,status,recruitment_locations(id,location_code,city,province,district,industrial_zone))")
                  .eq("status", "active").order("company_name").execute())
        companies = result.data or []
        for company in companies:
            company["job_openings"] = [
                job for job in (company.get("job_openings") or [])
                if job.get("status") == "open"
            ]
        return companies

    def upsert_company(self, company_code: str, company_name: str) -> dict[str, Any]:
        existing = (self.client.table("companies").select("*")
                    .eq("company_code", company_code).limit(1).execute())
        payload = {"company_code": company_code, "company_name": company_name,
                   "short_name": company_name, "status": "active"}
        if existing.data:
            return self.client.table("companies").update(payload).eq(
                "id", existing.data[0]["id"]
            ).execute().data[0]
        return self.client.table("companies").insert(payload).execute().data[0]

    def upsert_location(
        self,
        *,
        location_code: str,
        city: str,
        industrial_zone: str | None,
        address: str | None,
    ) -> dict[str, Any]:
        existing = (self.client.table("recruitment_locations").select("*")
                    .eq("location_code", location_code).limit(1).execute())
        if not existing.data and industrial_zone:
            existing = (self.client.table("recruitment_locations").select("*")
                        .eq("city", city).eq("industrial_zone", industrial_zone)
                        .limit(1).execute())
        payload = {"location_code": location_code, "city": city, "province": city,
                   "industrial_zone": industrial_zone, "address": address,
                   "status": "active"}
        if existing.data:
            payload["location_code"] = existing.data[0]["location_code"]
            return self.client.table("recruitment_locations").update(payload).eq(
                "id", existing.data[0]["id"]
            ).execute().data[0]
        return self.client.table("recruitment_locations").insert(payload).execute().data[0]

    def upsert_job_opening(
        self,
        *,
        company_id: str,
        location_id: str,
        job_code: str,
        job_title: str,
        description: str,
    ) -> dict[str, Any]:
        existing = (self.client.table("job_openings").select("*")
                    .eq("job_code", job_code).limit(1).execute())
        payload = {"company_id": company_id, "location_id": location_id,
                   "job_code": job_code, "job_title": job_title,
                   "description": description, "status": "open"}
        if existing.data:
            return self.client.table("job_openings").update(payload).eq(
                "id", existing.data[0]["id"]
            ).execute().data[0]
        return self.client.table("job_openings").insert(payload).execute().data[0]

    def detect_company(self, message: str) -> dict[str, Any] | None:
        matches: list[tuple[int, dict[str, Any]]] = []
        for company in self.list_active_companies():
            aliases = {str(company.get(key) or "").strip() for key in ("company_code", "company_name", "short_name")}
            for alias in aliases:
                if not alias:
                    continue
                found = list(re.finditer(rf"(?<!\w){re.escape(alias)}(?!\w)", message or "", re.IGNORECASE))
                if found:
                    matches.append((found[-1].start(), company))
        return max(matches, key=lambda item: item[0])[1] if matches else None

    def active_job_for_company(self, company_id: str) -> dict[str, Any] | None:
        result = (self.client.table("job_openings")
                  .select("*,companies(*),recruitment_locations(*)")
                  .eq("company_id", company_id).eq("status", "open")
                  .order("created_at", desc=True).limit(1).execute())
        return result.data[0] if result.data else None

    def list_conversation_contexts(self, conversation_id: str) -> list[dict[str, Any]]:
        result = (self.client.table("conversation_job_contexts")
                  .select("*,job_openings(*,companies(*),recruitment_locations(*))")
                  .eq("conversation_id", conversation_id)
                  .order("last_mentioned_at", desc=True).execute())
        return result.data or []

    def set_active_job(self, conversation_id: str, job: dict[str, Any]) -> dict[str, Any]:
        self.client.table("conversation_job_contexts").update({"is_active": False}).eq(
            "conversation_id", conversation_id).eq("is_active", True).execute()
        existing = (self.client.table("conversation_job_contexts").select("*")
                    .eq("conversation_id", conversation_id)
                    .eq("job_opening_id", job["id"]).limit(1).execute())
        now = datetime.now(timezone.utc).isoformat()
        if existing.data:
            row = existing.data[0]
            payload = {"is_active": True, "last_mentioned_at": now,
                       "mention_count": int(row.get("mention_count") or 0) + 1,
                       "updated_at": now}
            return self.client.table("conversation_job_contexts").update(payload).eq("id", row["id"]).execute().data[0]
        return self.client.table("conversation_job_contexts").insert({
            "conversation_id": conversation_id, "job_opening_id": job["id"], "is_active": True,
        }).execute().data[0]

    def list_candidate_interests(self, customer_id: str) -> list[dict[str, Any]]:
        result = (self.client.table("candidate_job_interests")
                  .select("*,job_openings(*,companies(*),recruitment_locations(*))")
                  .eq("customer_id", customer_id)
                  .order("last_interested_at", desc=True).execute())
        return result.data or []

    def upsert_interest(self, customer_id: str, job_opening_id: str, status: str) -> None:
        now = datetime.now(timezone.utc).isoformat()
        self.client.table("candidate_job_interests").upsert({
            "customer_id": customer_id, "job_opening_id": job_opening_id,
            "interest_status": status, "last_interested_at": now, "updated_at": now,
        }, on_conflict="customer_id,job_opening_id").execute()

    def mark_topics(self, conversation_id: str, job_opening_id: str, topics: list[str]) -> dict[str, Any]:
        allowed = {"explained_salary", "explained_work_schedule", "explained_new_hire_bonus",
                   "explained_minimum_requirements", "explained_required_documents"}
        updates = {topic: True for topic in topics if topic in allowed}
        if updates:
            updates["updated_at"] = datetime.now(timezone.utc).isoformat()
            result = self.client.table("conversation_job_contexts").update(updates).eq(
                "conversation_id", conversation_id).eq("job_opening_id", job_opening_id).execute()
            return result.data[0] if result.data else {}
        result = self.client.table("conversation_job_contexts").select("*").eq(
            "conversation_id", conversation_id).eq("job_opening_id", job_opening_id).limit(1).execute()
        return result.data[0] if result.data else {}
