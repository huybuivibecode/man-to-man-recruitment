from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
import time
from typing import Any

import httpx

from app.models import CandidateContext, ConsultationFlags
from app.repositories import CandidateRepository, ConversationRepository, RecruitmentRepository


CANDIDATE_FIELDS = {
    "full_name",
    "phone",
    "preferred_company",
    "other_company_name",
    "date_of_birth",
    "birth_year",
    "education_level",
    "preferred_shift",
    "interview_available_at",
    "interview_availability_note",
}

LLM_HISTORY_LIMIT = 8
LLM_MESSAGE_MAX_CHARS = 1_200


def _history_for_llm(history: list[dict[str, Any]]) -> list[dict[str, str]]:
    """Return bounded conversational text without trace/metadata.

    Message metadata contains full prompts and execution traces for the debug UI.
    It must never be fed back into the model on the next turn.
    """
    compact: list[dict[str, str]] = []
    for item in history[-LLM_HISTORY_LIMIT:]:
        message = str(item.get("message") or "").strip()
        if not message:
            continue
        compact.append(
            {
                "sender_type": str(item.get("sender_type") or "unknown"),
                "message": message[:LLM_MESSAGE_MAX_CHARS],
            }
        )
    return compact


def _valid_iso_date(value: Any) -> str | None:
    """Return a PostgreSQL-safe ISO date or None for incomplete dates."""
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    text = str(value or "").strip()
    try:
        return date.fromisoformat(text).isoformat()
    except ValueError:
        return None


def _valid_iso_timestamp(value: Any) -> str | None:
    """Return an ISO timestamp only when date, time and UTC offset are explicit."""
    if isinstance(value, datetime):
        parsed = value
    else:
        text = str(value or "").strip()
        if "T" not in text and " " not in text:
            return None
        try:
            parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
        except ValueError:
            return None
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        return None
    return parsed.isoformat()


def _normalize_profile_updates(fields: dict[str, Any]) -> dict[str, Any]:
    """Validate LLM extracted values before they reach typed database columns."""
    updates = {
        key: value
        for key, value in fields.items()
        if key in CANDIDATE_FIELDS and value not in (None, "", [])
    }

    if "phone" in updates:
        phone = str(updates["phone"]).strip().replace(" ", "").replace("-", "")
        digits = phone[1:] if phone.startswith("+") else phone
        if digits.isdigit() and 9 <= len(digits) <= 15:
            updates["phone"] = phone
        else:
            updates.pop("phone")

    if "date_of_birth" in updates:
        normalized_birth_date = _valid_iso_date(updates["date_of_birth"])
        if normalized_birth_date:
            updates["date_of_birth"] = normalized_birth_date
        else:
            updates.pop("date_of_birth")

    if "birth_year" in updates:
        try:
            birth_year = int(updates["birth_year"])
        except (TypeError, ValueError):
            updates.pop("birth_year")
        else:
            current_year = datetime.now(timezone.utc).year
            if 1900 <= birth_year <= current_year:
                updates["birth_year"] = birth_year
            else:
                updates.pop("birth_year")

    if "preferred_shift" in updates:
        preferred_shift = " ".join(str(updates["preferred_shift"]).split()).strip()
        if preferred_shift:
            updates["preferred_shift"] = preferred_shift[:100]
        else:
            updates.pop("preferred_shift")

    if "interview_available_at" in updates:
        original_value = str(updates["interview_available_at"]).strip()
        normalized_timestamp = _valid_iso_timestamp(original_value)
        if normalized_timestamp:
            updates["interview_available_at"] = normalized_timestamp
        else:
            updates.pop("interview_available_at")
            updates.setdefault("interview_availability_note", original_value)

    return updates


class CandidateService:
    def __init__(
        self,
        candidates: CandidateRepository,
        conversations: ConversationRepository,
        recruitment: RecruitmentRepository | None = None,
    ) -> None:
        self.candidates = candidates
        self.conversations = conversations
        self.recruitment = recruitment

    def load_context(self, session_id: str, message: str) -> CandidateContext:
        """Load Agent context, retrying only transient transport failures.

        Supabase occasionally closes a pooled HTTP connection while the local
        consoles are polling. The operations in this read path are idempotent,
        so retrying the complete context load is safe and avoids an unnecessary
        human handoff for a short-lived network failure.
        """
        transient_errors = (
            httpx.RemoteProtocolError,
            httpx.ConnectError,
            httpx.ReadError,
            httpx.ConnectTimeout,
            httpx.ReadTimeout,
            httpx.PoolTimeout,
        )
        for attempt, delay in enumerate((0.0, 0.25, 0.75), start=1):
            if delay:
                time.sleep(delay)
            try:
                return self._load_context_once(session_id, message)
            except transient_errors:
                if attempt == 3:
                    raise
        raise RuntimeError("Unable to load candidate context")

    def _load_context_once(self, session_id: str, message: str) -> CandidateContext:
        customer = self.candidates.get_or_create_tester(session_id)
        conversation = self.conversations.get_or_create(customer["id"], session_id)
        stored_context = self.conversations.get_context(conversation["id"])
        history = self.conversations.recent_messages(conversation["id"])
        snapshot = stored_context.get("context_snapshot") or {}
        if history and str(history[-1].get("id")) == snapshot.get("pending_user_message_id"):
            history = history[:-1]
        llm_history = _history_for_llm(history)
        if (
            llm_history
            and llm_history[-1].get("sender_type") == "customer"
            and llm_history[-1].get("message") == message.strip()
        ):
            llm_history.pop()

        companies = self.recruitment.list_active_companies() if self.recruitment else []
        mentioned_company_row = self.recruitment.detect_company(message) if self.recruitment else None
        mentioned_company = (
            str(mentioned_company_row.get("company_code")) if mentioned_company_row else None
        )
        stored_company = customer.get("preferred_company")
        active_company = mentioned_company or stored_company
        job_contexts = self.recruitment.list_conversation_contexts(conversation["id"]) if self.recruitment else []
        active_job_context = next((item for item in job_contexts if item.get("is_active")), None)
        active_job = (active_job_context or {}).get("job_openings")
        if mentioned_company_row and self.recruitment:
            matching_job = self.recruitment.active_job_for_company(str(mentioned_company_row["id"]))
            if matching_job:
                self.recruitment.set_active_job(conversation["id"], matching_job)
                job_contexts = self.recruitment.list_conversation_contexts(conversation["id"])
                active_job_context = next((item for item in job_contexts if item.get("is_active")), None)
                active_job = matching_job
        elif active_job:
            active_company_row = active_job.get("companies") or {}
            active_company = str(active_company_row.get("company_code") or active_company or "") or None
        active_flags = ConsultationFlags.model_validate(active_job_context or {})

        last_message_at = history[-1].get("created_at") if history else None
        needs_greeting = not history
        if last_message_at:
            try:
                parsed = datetime.fromisoformat(last_message_at.replace("Z", "+00:00"))
                needs_greeting = datetime.now(timezone.utc) - parsed > timedelta(days=30)
            except ValueError:
                needs_greeting = False

        profile = {field: customer.get(field) for field in CANDIDATE_FIELDS}
        if mentioned_company:
            profile["preferred_company"] = mentioned_company
        return CandidateContext(
            customer_id=str(customer["id"]),
            conversation_id=str(conversation["id"]),
            session_id=session_id,
            current_message=message,
            active_company=active_company,
            active_company_id=str((active_job or {}).get("company_id") or "") or None,
            active_job_opening_id=str((active_job or {}).get("id") or "") or None,
            active_job=active_job,
            available_companies=companies,
            job_interests=(self.recruitment.list_candidate_interests(customer["id"]) if self.recruitment else []),
            conversation_job_contexts=job_contexts,
            company_changed=bool(mentioned_company and stored_company and mentioned_company != stored_company),
            candidate_profile=profile,
            consultation_flags=active_flags,
            conversation_history=llm_history,
            needs_greeting=needs_greeting,
        )

    def update_profile(
        self, customer_id: str, fields: dict[str, Any], conversation_id: str | None = None
    ) -> dict[str, Any]:
        updates = _normalize_profile_updates(fields)
        self.candidates.update(customer_id, updates)
        if conversation_id and updates:
            confirmed: dict[str, bool] = {}
            if "preferred_company" in updates:
                confirmed["confirmed_preferred_company"] = True
            if "full_name" in updates:
                confirmed["confirmed_full_name"] = True
            if "phone" in updates:
                confirmed["confirmed_phone"] = True
            if "date_of_birth" in updates or "birth_year" in updates:
                confirmed["confirmed_date_of_birth"] = True
            if "education_level" in updates:
                confirmed["confirmed_education_level"] = True
            if "preferred_shift" in updates:
                confirmed["confirmed_preferred_shift"] = True
            if "interview_available_at" in updates or "interview_availability_note" in updates:
                confirmed["confirmed_interview_availability"] = True
            if confirmed:
                self.conversations.update_context(conversation_id, confirmed)
        return updates

    def mark_interviewed(self, customer_id: str) -> None:
        self.candidates.update(customer_id, {"status": "interviewed"})

    def update_job_interest(self, customer_id: str, job_opening_id: str, status: str) -> None:
        if not self.recruitment:
            return
        self.recruitment.upsert_interest(customer_id, job_opening_id, status)
