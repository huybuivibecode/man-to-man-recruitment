from typing import Any

from pydantic import BaseModel, Field


class ChatTraceStep(BaseModel):
    order: int
    tool: str
    success: bool
    error: str | None = None


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=10_000)
    session_id: str = Field(default="tester", min_length=1, max_length=255)


class ChatResponse(BaseModel):
    message: str
    session_id: str
    steps: int
    selected_action: str | None = None
    reason_summary: str | None = None
    execution_trace: list[dict[str, Any]] = Field(default_factory=list)
    trace: list[ChatTraceStep] = Field(default_factory=list)
