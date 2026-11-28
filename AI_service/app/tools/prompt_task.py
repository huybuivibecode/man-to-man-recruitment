from __future__ import annotations

from typing import Any

from app.services import LLMService, PromptService
from app.tools.base import AgentRuntimeContext, BaseTool


class PromptTaskTool(BaseTool):
    """Base for one-purpose LLM tools backed by a dedicated prompt file."""

    prompt_name: str

    def __init__(self, llm: LLMService, prompts: PromptService) -> None:
        self.llm = llm
        self.prompts = prompts

    def execute(self, context: AgentRuntimeContext, **arguments: Any) -> dict[str, Any]:
        result = self.llm.generate_json(self.prompts.load(self.prompt_name), arguments)
        context.memory[self.name] = result
        return result


class InspectRecruitmentEmailTool(PromptTaskTool):
    name = "inspect_recruitment_email"
    description = "Phân loại email có phải hồ sơ ứng tuyển bằng LLM."
    prompt_name = "email_application_check"
    parameters = {
        "type": "object",
        "properties": {
            "subject": {"type": "string"},
            "body": {"type": "string"},
            "attachments": {"type": "array", "items": {"type": "string"}},
        },
        "required": ["subject", "body"],
    }


class ExtractCVTool(PromptTaskTool):
    name = "extract_cv"
    description = "Trích xuất dữ liệu có cấu trúc từ nội dung CV."
    prompt_name = "cv_extract"
    parameters = {
        "type": "object",
        "properties": {"cv_text": {"type": "string"}},
        "required": ["cv_text"],
    }


class MatchCandidateTool(PromptTaskTool):
    name = "match_candidate_to_job"
    description = "Đối chiếu hồ sơ với yêu cầu vị trí tuyển dụng."
    prompt_name = "job_match"
    parameters = {
        "type": "object",
        "properties": {
            "candidate_profile": {"type": "object"},
            "job_requirements": {"type": "object"},
        },
        "required": ["candidate_profile", "job_requirements"],
    }


class DraftEmailTool(PromptTaskTool):
    name = "draft_email"
    description = "Soạn bản nháp email phản hồi tuyển dụng, không tự gửi."
    prompt_name = "email_response"
    parameters = {
        "type": "object",
        "properties": {
            "recipient_name": {"type": "string"},
            "decision": {"type": "string"},
            "reason": {"type": "string"},
            "next_step": {"type": ["string", "null"]},
        },
        "required": ["recipient_name", "decision", "reason"],
    }


class ValidateResponseTool(PromptTaskTool):
    name = "validate_response"
    description = "Kiểm tra câu trả lời dự kiến với nguồn RAG trước khi gửi."
    prompt_name = "validator"
    parameters = {
        "type": "object",
        "properties": {
            "answer": {"type": "string"},
            "sources": {"type": "array", "items": {"type": "object"}},
            "company": {"type": ["string", "null"]},
        },
        "required": ["answer", "sources"],
    }
