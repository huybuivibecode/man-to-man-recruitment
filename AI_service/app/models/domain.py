from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


CONSULTATION_TOPICS = (
    "explained_salary",
    "explained_work_schedule",
    "explained_new_hire_bonus",
    "explained_minimum_requirements",
    "explained_required_documents",
)


class ConsultationFlags(BaseModel):
    explained_salary: bool = False
    explained_work_schedule: bool = False
    explained_new_hire_bonus: bool = False
    explained_minimum_requirements: bool = False
    explained_required_documents: bool = False


class CandidateContext(BaseModel):
    customer_id: str
    conversation_id: str
    session_id: str
    current_message: str
    active_company: str | None = None
    active_company_id: str | None = None
    active_job_opening_id: str | None = None
    active_job: dict[str, Any] | None = None
    available_companies: list[dict[str, Any]] = Field(default_factory=list)
    job_interests: list[dict[str, Any]] = Field(default_factory=list)
    conversation_job_contexts: list[dict[str, Any]] = Field(default_factory=list)
    company_changed: bool = False
    candidate_profile: dict[str, Any] = Field(default_factory=dict)
    consultation_flags: ConsultationFlags = Field(default_factory=ConsultationFlags)
    conversation_history: list[dict[str, Any]] = Field(default_factory=list)
    needs_greeting: bool = False


class KnowledgeMatch(BaseModel):
    source_id: str
    content: str
    similarity: float | None = None
    company: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)
