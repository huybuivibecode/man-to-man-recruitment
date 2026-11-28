from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field


ActionName = Literal[
    "DISCOVER_CUSTOMER_INTENT",
    "COLLECT_CANDIDATE_INFORMATION",
    "PROVIDE_MISSING_INFORMATION",
    "ANSWER_CUSTOMER_QUESTION",
    "SCHEDULE_INTERVIEW",
    "HANDOFF_TO_CONSULTANT",
]


class ReasonDecision(BaseModel):
    """Structured output from the context-reasoning LLM."""

    next_action: ActionName
    reason_summary: str
    active_company: str | None = None
    rag_required: bool = False
    rag_queries: list[str] = Field(default_factory=list)
    requested_topics: list[str] = Field(default_factory=list)
    missing_field: str | None = None
    candidate_updates: dict[str, Any] = Field(default_factory=dict)
    interview_time: str | None = None
    handoff_reason: str | None = None


class ResponseDraft(BaseModel):
    """Structured output from the selected Action prompt."""

    message: str
    source_ids: list[str] = Field(default_factory=list)
    informed_topics: list[str] = Field(default_factory=list)


class ToolCallResult(BaseModel):
    tool: str
    success: bool
    data: dict[str, Any] = Field(default_factory=dict)
    error: str | None = None


class AgentResult(BaseModel):
    answer: str
    session_id: str
    steps: int
    selected_action: ActionName | None = None
    reason_summary: str | None = None
    execution_trace: list[dict[str, Any]] = Field(default_factory=list)
    tool_trace: list[ToolCallResult] = Field(default_factory=list)
