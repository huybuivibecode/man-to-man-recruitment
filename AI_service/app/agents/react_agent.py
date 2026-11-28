from __future__ import annotations

from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

from app.models import CONSULTATION_TOPICS
from app.schemas import AgentResult, ReasonDecision, ResponseDraft, ToolCallResult
from app.services import LLMService, PromptService, discovery_message, select_jobs_for_location
from app.tools import AgentRuntimeContext, ToolRegistry
from app.utils.interview_time import normalize_interview_datetime


ACTION_PROMPTS = {
    "DISCOVER_CUSTOMER_INTENT": "actions/discover_customer_intent",
    "COLLECT_CANDIDATE_INFORMATION": "actions/collect_candidate_information",
    "PROVIDE_MISSING_INFORMATION": "actions/provide_missing_information",
    "ANSWER_CUSTOMER_QUESTION": "actions/answer_customer_question",
    "SCHEDULE_INTERVIEW": "actions/schedule_interview",
    "HANDOFF_TO_CONSULTANT": "actions/handoff_to_consultant",
}


def _is_simple_acknowledgement(message: str) -> bool:
    normalized = " ".join(message.lower().strip(" .,!?").split())
    return normalized in {
        "cảm ơn", "cám ơn", "cam on", "cảm ơn bạn", "cám ơn bạn",
        "ok cảm ơn", "ok cám ơn", "vâng cảm ơn", "dạ cảm ơn",
        "ok", "okay", "vâng", "dạ", "được rồi",
    }


class RecruitmentReActAgent:
    """Reason LLM → one of six Actions → tools → Action response prompt."""

    def __init__(self, llm: LLMService, prompts: PromptService, tools: ToolRegistry, max_steps: int = 8) -> None:
        self.llm = llm
        self.prompts = prompts
        self.tools = tools
        self.max_steps = max_steps

    def _execute(self, trace: list[ToolCallResult], runtime: AgentRuntimeContext, tool: str, arguments: dict[str, Any]) -> ToolCallResult:
        tool_steps = sum(1 for item in runtime.memory.setdefault("execution_trace", []) if item.get("type") == "tool")
        if tool_steps >= self.max_steps:
            raise RuntimeError(f"Agent exceeded tool step limit ({self.max_steps})")
        step = {
            "order": len(runtime.memory.setdefault("execution_trace", [])) + 1,
            "type": "tool",
            "name": tool,
            "input": arguments,
        }
        result = self.tools.execute(tool, runtime, arguments)
        trace.append(result)
        step["output"] = result.model_dump(mode="json")
        runtime.memory["execution_trace"].append(step)
        return result

    @staticmethod
    def _rag_queries(values: list[str], fallback: str) -> list[str]:
        """Deduplicate queries and cap embedding calls per customer turn."""
        result: list[str] = []
        seen: set[str] = set()
        for value in values or [fallback]:
            query = " ".join(str(value).split()).strip()
            key = query.casefold()
            if query and key not in seen:
                result.append(query[:500])
                seen.add(key)
            if len(result) == 2:
                break
        return result

    @staticmethod
    def _compact_observations(observations: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Keep only grounded fields required by the response LLM."""
        compact: list[dict[str, Any]] = []
        for item in observations:
            data = item.get("data") or {}
            matches = []
            for match in (data.get("matches") or [])[:3]:
                matches.append({
                    "source_id": match.get("source_id"),
                    "content": str(match.get("content") or "")[:1_600],
                    "similarity": match.get("similarity"),
                    "company": match.get("company"),
                })
            compact.append({
                "tool": item.get("tool"),
                "success": item.get("success"),
                "error": item.get("error"),
                "data": {"company": data.get("company"), "matches": matches},
            })
        return compact

    def run(self, message: str, session_id: str) -> AgentResult:
        runtime = AgentRuntimeContext(session_id=session_id, user_message=message)
        trace: list[ToolCallResult] = []
        loaded = self._execute(trace, runtime, "load_candidate", {})
        if not loaded.success or not runtime.candidate:
            raise RuntimeError(loaded.error or "Cannot load candidate context")

        catalog_selection = select_jobs_for_location(
            message,
            runtime.candidate.available_companies,
            runtime.candidate.job_interests,
        )
        reason_catalog = (
            catalog_selection.catalog
            if catalog_selection.location_detected
            else runtime.candidate.available_companies
        )
        runtime.memory["execution_trace"].append({
            "order": len(runtime.memory["execution_trace"]) + 1,
            "type": "rule",
            "name": "location_catalog_selection",
            "input": {"current_message": message},
            "output": {
                "location": catalog_selection.location_label,
                "matched_job_ids": [item["job"].get("id") for item in catalog_selection.matched_jobs],
                "total_jobs": catalog_selection.total_jobs,
            },
        })

        reason_prompt = self.prompts.load("context_reasoning")
        reason_payload = {
                "current_datetime": datetime.now(ZoneInfo("Asia/Ho_Chi_Minh")).isoformat(),
                "current_message": message,
                "conversation_history": runtime.candidate.conversation_history,
                "candidate_profile": runtime.candidate.candidate_profile,
                "active_company": runtime.candidate.active_company,
                "active_company_id": runtime.candidate.active_company_id,
                "active_job_opening_id": runtime.candidate.active_job_opening_id,
                "active_job": runtime.candidate.active_job,
                "available_companies": reason_catalog,
                "job_interests": runtime.candidate.job_interests,
                "conversation_job_contexts": runtime.candidate.conversation_job_contexts,
                "company_changed": runtime.candidate.company_changed,
                "consultation_flags": runtime.candidate.consultation_flags.model_dump(),
                "needs_greeting": runtime.candidate.needs_greeting,
        }
        reason_raw = self.llm.generate_json(reason_prompt, reason_payload)
        runtime.memory["execution_trace"].append({
            "order": len(runtime.memory["execution_trace"]) + 1,
            "type": "llm",
            "name": "reason_llm",
            "prompt_name": "context_reasoning",
            "prompt": reason_prompt,
            "input": reason_payload,
            "output": reason_raw,
        })
        reason = ReasonDecision.model_validate(reason_raw)
        if _is_simple_acknowledgement(message):
            reason.next_action = "DISCOVER_CUSTOMER_INTENT"
            reason.reason_summary = "Khách chỉ xác nhận hoặc cảm ơn; không chủ động gọi RAG"
            reason.rag_required = False
            reason.rag_queries = []
            reason.requested_topics = []
            reason.missing_field = None
            reason.interview_time = None
            reason.handoff_reason = None
        if reason.active_company:
            runtime.candidate.active_company = reason.active_company

        if reason.candidate_updates:
            updated = self._execute(trace, runtime, "update_candidate", {"fields": reason.candidate_updates})
            if not updated.success:
                raise RuntimeError(updated.error or "Cannot update candidate")

        observations: list[dict[str, Any]] = []
        action = reason.next_action
        if action == "COLLECT_CANDIDATE_INFORMATION" and runtime.candidate.active_job_opening_id:
            interest = self._execute(trace, runtime, "update_job_interest", {"status": "applying"})
            observations.append(interest.model_dump(mode="json"))
        if action in {"ANSWER_CUSTOMER_QUESTION", "PROVIDE_MISSING_INFORMATION"}:
            for query in self._rag_queries(reason.rag_queries, message):
                result = self._execute(trace, runtime, "retrieve_knowledge", {
                    "query": query,
                    "company": runtime.candidate.active_company,
                    "company_id": runtime.candidate.active_company_id,
                    "job_opening_id": runtime.candidate.active_job_opening_id,
                    "top_k": 3,
                })
                observations.append(result.model_dump(mode="json"))
            if not any(item.get("data", {}).get("matches") for item in observations if item.get("success")):
                action = "HANDOFF_TO_CONSULTANT"
                reason.next_action = action
                reason.handoff_reason = "Không tìm thấy nguồn kiến thức phù hợp"

        if action == "SCHEDULE_INTERVIEW":
            availability_note = str(
                runtime.candidate.candidate_profile.get("interview_availability_note") or ""
            )
            scheduled_for = normalize_interview_datetime(
                reason.interview_time
                or runtime.candidate.candidate_profile.get("interview_available_at"),
                availability_note,
            )
            if not scheduled_for:
                action = "COLLECT_CANDIDATE_INFORMATION"
                reason.next_action = action
                reason.missing_field = "interview_availability"
                reason.interview_time = None
                reason.reason_summary = "Thời gian phỏng vấn chưa đủ ngày, tháng và giờ hợp lệ"
            else:
                reason.interview_time = scheduled_for
                result = self._execute(trace, runtime, "schedule_interview", {"scheduled_for": scheduled_for})
                observations.append(result.model_dump(mode="json"))
                if not result.success:
                    action = "HANDOFF_TO_CONSULTANT"
                    reason.next_action = action
                    reason.handoff_reason = result.error or "Không thể tạo lịch phỏng vấn"

        if action == "HANDOFF_TO_CONSULTANT":
            result = self._execute(trace, runtime, "handoff_to_consultant", {
                "reason": reason.handoff_reason or "Cần nhân viên tư vấn hỗ trợ",
                "summary": reason.reason_summary,
            })
            observations.append(result.model_dump(mode="json"))

        action_prompt_name = ACTION_PROMPTS[action]
        action_payload = {
                "current_message": message,
                "reason_decision": reason.model_dump(mode="json"),
                "candidate_profile": runtime.candidate.candidate_profile,
                "consultation_flags": runtime.candidate.consultation_flags.model_dump(),
                "active_job": runtime.candidate.active_job,
                "recruitment_catalog": reason_catalog,
                "job_interests": runtime.candidate.job_interests,
                "observations": self._compact_observations(observations),
        }
        rule_discovery_response = (
            discovery_message(catalog_selection)
            if action == "DISCOVER_CUSTOMER_INTENT"
            else None
        )
        if _is_simple_acknowledgement(message):
            response_raw = {
                "message": "Dạ, rất vui được hỗ trợ bạn. Bạn còn cần mình hỗ trợ thêm thông tin gì không ạ?",
                "source_ids": [],
                "informed_topics": [],
            }
            runtime.memory["execution_trace"].append({
                "order": len(runtime.memory["execution_trace"]) + 1,
                "type": "rule",
                "name": "simple_acknowledgement_response",
                "input": {"current_message": message},
                "output": response_raw,
            })
        elif rule_discovery_response:
            response_raw = {
                "message": rule_discovery_response,
                "source_ids": [],
                "informed_topics": [],
            }
            runtime.memory["execution_trace"].append({
                "order": len(runtime.memory["execution_trace"]) + 1,
                "type": "rule",
                "name": "location_discovery_response",
                "input": {"location": catalog_selection.location_label},
                "output": response_raw,
            })
        else:
            action_prompt = self.prompts.load(action_prompt_name)
            response_raw = self.llm.generate_json(action_prompt, action_payload)
            runtime.memory["execution_trace"].append({
                "order": len(runtime.memory["execution_trace"]) + 1,
                "type": "llm",
                "name": f"action_response:{action}",
                "prompt_name": action_prompt_name,
                "prompt": action_prompt,
                "input": action_payload,
                "output": response_raw,
            })
        response = ResponseDraft.model_validate(response_raw)
        if not response.message.strip():
            raise RuntimeError("Action response must not be empty")
        informed_topics = [topic for topic in response.informed_topics if topic in CONSULTATION_TOPICS]
        recorded = self._execute(trace, runtime, "record_interaction", {
            "agent_message": response.message.strip(),
            "informed_topics": informed_topics,
            "action": action,
            "source_ids": response.source_ids,
            "process_trace": runtime.memory["execution_trace"] + [{
                "order": len(runtime.memory["execution_trace"]) + 1,
                "type": "tool",
                "name": "record_interaction",
                "input": {
                    "action": action,
                    "source_ids": response.source_ids,
                    "informed_topics": informed_topics,
                },
            }],
        })
        if not recorded.success:
            raise RuntimeError(recorded.error or "Cannot record interaction")
        return AgentResult(
            answer=response.message.strip(),
            session_id=session_id,
            steps=2 + len(trace),
            selected_action=action,
            reason_summary=reason.reason_summary,
            execution_trace=runtime.memory["execution_trace"],
            tool_trace=trace,
        )
