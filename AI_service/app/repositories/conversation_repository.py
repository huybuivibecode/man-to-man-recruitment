from __future__ import annotations

import time
from datetime import datetime, timezone
from typing import Any

import httpx
from supabase import Client

from app.utils.web_chat import WEB_SESSION_PREFIX


class ConversationRepository:
    LEGACY_CONTEXT_FIELDS = {
        "explained_salary",
        "explained_work_schedule",
        "explained_new_hire_bonus",
        "explained_minimum_requirements",
        "explained_required_documents",
    }

    def __init__(self, client: Client) -> None:
        self.client = client

    def get_or_create(self, customer_id: str, session_id: str) -> dict[str, Any]:
        result = (
            self.client.table("conversations")
            .select("*")
            .eq("external_conversation_id", session_id)
            .limit(1)
            .execute()
        )
        if result.data:
            conversation = result.data[0]
        else:
            conversation = (
                self.client.table("conversations")
                .insert(
                    {
                        "customer_id": customer_id,
                        "platform": "messenger",
                        "external_conversation_id": session_id,
                        "workflow_step": "GREETING",
                        "status": "active",
                    }
                )
                .execute()
                .data[0]
            )
        self.client.table("conversation_contexts").upsert(
            {"conversation_id": conversation["id"]}, on_conflict="conversation_id"
        ).execute()
        return conversation

    def get_context(self, conversation_id: str) -> dict[str, Any]:
        result = (
            self.client.table("conversation_contexts")
            .select("*")
            .eq("conversation_id", conversation_id)
            .limit(1)
            .execute()
        )
        return result.data[0] if result.data else {}

    def get_by_session(self, session_id: str) -> dict[str, Any] | None:
        result = (
            self.client.table("conversations")
            .select("*")
            .eq("external_conversation_id", session_id)
            .limit(1)
            .execute()
        )
        return result.data[0] if result.data else None

    def recent_messages(self, conversation_id: str, limit: int = 20, *, include_trace: bool = True) -> list[dict[str, Any]]:
        metadata_column = "metadata" if include_trace else "attachment:metadata->attachment"
        for attempt in range(2):
            try:
                result = (
                    self.client.table("messages")
                    .select("id,sender_type,message,created_at," + metadata_column)
                    .eq("conversation_id", conversation_id)
                    .order("created_at", desc=True)
                    .limit(limit)
                    .execute()
                )
                break
            except httpx.RemoteProtocolError:
                if attempt == 1:
                    raise
                time.sleep(0.25)
        rows = list(reversed(result.data or []))
        if not include_trace:
            for row in rows:
                attachment = row.pop("attachment", None)
                row["metadata"] = {"attachment": attachment} if attachment else {}
        return rows

    def external_message_exists(self, external_message_id: str) -> bool:
        result = (self.client.table("messages").select("id")
                  .eq("external_message_id", external_message_id).limit(1).execute())
        return bool(result.data)

    def set_latest_customer_external_id(
        self, conversation_id: str, external_message_id: str
    ) -> None:
        result = (self.client.table("messages").select("id")
                  .eq("conversation_id", conversation_id).eq("sender_type", "customer")
                  .order("created_at", desc=True).limit(1).execute())
        if result.data:
            self.client.table("messages").update(
                {"external_message_id": external_message_id}
            ).eq("id", result.data[0]["id"]).execute()

    def update_context(self, conversation_id: str, fields: dict[str, Any]) -> None:
        safe_fields = {
            key: value for key, value in fields.items()
            if key not in self.LEGACY_CONTEXT_FIELDS
        }
        if not safe_fields:
            return
        self.client.table("conversation_contexts").update(safe_fields).eq(
            "conversation_id", conversation_id
        ).execute()

    def update_conversation(self, conversation_id: str, fields: dict[str, Any]) -> None:
        self.client.table("conversations").update(fields).eq("id", conversation_id).execute()

    def claim_conversation(self, conversation: dict[str, Any], employee_id: str, accepted_at: str) -> bool:
        query = (self.client.table("conversations").update({
            "assigned_employee_id": employee_id, "assigned_at": accepted_at,
            "chat_mode": "consultant", "status": "active",
        }).eq("id", conversation["id"]).eq("status", conversation["status"]))
        if conversation.get("assigned_employee_id"):
            query = query.eq("assigned_employee_id", employee_id)
        else:
            query = query.is_("assigned_employee_id", "null")
        return bool(query.execute().data)

    def append_exchange(
        self,
        conversation_id: str,
        user_message: str,
        agent_message: str,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, str]:
        base_metadata = metadata or {}
        # Full execution traces are useful for the debug UI, but duplicating them
        # on the user row doubles storage and makes accidental prompt replay worse.
        user_metadata = {
            "source": base_metadata.get("source"),
            "role": "user",
        }
        assistant_metadata = {**base_metadata, "role": "assistant"}
        rows = self.client.table("messages").insert(
            [
                {
                    "conversation_id": conversation_id,
                    "sender_type": "customer",
                    "message": user_message,
                    "metadata": user_metadata,
                },
                {
                    "conversation_id": conversation_id,
                    "sender_type": "ai",
                    "message": agent_message,
                    "metadata": assistant_metadata,
                },
            ]
        ).execute().data or []
        return {
            "user_message_id": str(rows[0]["id"]) if len(rows) > 0 else "",
            "assistant_message_id": str(rows[1]["id"]) if len(rows) > 1 else "",
        }

    def create_agent_run(
        self,
        *,
        conversation_id: str,
        user_message_id: str | None,
        assistant_message_id: str | None,
        selected_action: str | None,
        reason_summary: str | None,
        model: str | None,
        process_trace: list[dict[str, Any]],
    ) -> dict[str, Any]:
        run = self.client.table("agent_runs").insert({
            "conversation_id": conversation_id,
            "user_message_id": user_message_id or None,
            "assistant_message_id": assistant_message_id or None,
            "selected_action": selected_action,
            "reason_summary": reason_summary,
            "model": model,
        }).execute().data[0]
        steps = []
        for index, step in enumerate(process_trace, start=1):
            raw_type = str(step.get("type") or "tool")
            steps.append({
                "agent_run_id": run["id"],
                "step_order": index,
                "step_type": raw_type if raw_type in {"llm", "tool"} else "tool",
                "name": str(step.get("name") or "unknown")[:150],
                "prompt_name": step.get("prompt_name"),
                "prompt_text": step.get("prompt"),
                "input_json": step.get("input") or {},
                "output_json": step.get("output") or {},
                "success": not bool(step.get("error")),
                "error_message": step.get("error"),
            })
        if steps:
            self.client.table("agent_run_steps").insert(steps).execute()
        return run

    def list_handoffs(self, limit: int = 50) -> list[dict[str, Any]]:
        result = (
            self.client.table("conversation_handoffs")
            .select("id,conversation_id,reason,summary,status,claimed_by_employee_id,claimed_at,resolved_at,created_at,conversations(id,customer_id,platform,workflow_step,status,chat_mode,case_status,assigned_employee_id,updated_at,customers(full_name,phone,email,preferred_company))")
            .eq("status", "open")
            .order("created_at", desc=True)
            .limit(limit)
            .execute()
        )
        items = []
        for handoff in result.data or []:
            conversation = handoff.get("conversations") or {}
            items.append({
                **conversation,
                "handoff": {key: value for key, value in handoff.items() if key != "conversations"},
            })
        return items

    def conversation_detail(self, conversation_id: str, *, include_agent_runs: bool = True) -> dict[str, Any]:
        conversation_result = (
            self.client.table("conversations")
            .select("id,customer_id,assigned_employee_id,external_conversation_id,platform,status,chat_mode,case_status,assigned_at,closed_at,last_message_at,created_at,updated_at,customers(*)")
            .eq("id", conversation_id)
            .limit(1)
            .execute()
        )
        if not conversation_result.data:
            raise LookupError("Conversation not found")
        return {
            "conversation": conversation_result.data[0],
            "context": self.get_context(conversation_id),
            "messages": self.recent_messages(conversation_id, limit=100, include_trace=include_agent_runs),
            "handoff": self.latest_handoff(conversation_id),
            "interviews": self.list_interviews(conversation_id),
            "agent_runs": self.list_agent_runs(conversation_id) if include_agent_runs else [],
        }

    def list_waiting_web_chats(self, limit: int) -> list[dict[str, Any]]:
        result = (
            self.client.table("conversations")
            .select("id,status,case_status,updated_at,last_message_at,customers(full_name,phone,preferred_company),messages!inner()")
            .like("external_conversation_id", f"{WEB_SESSION_PREFIX}%")
            .is_("assigned_employee_id", "null")
            .neq("status", "closed")
            .eq("messages.sender_type", "customer")
            .order("last_message_at", desc=True, nullsfirst=False)
            .limit(limit)
            .execute()
        )
        return [{**item, "platform": "web"} for item in result.data or []]

    def list_agent_runs(self, conversation_id: str, limit: int = 50) -> list[dict[str, Any]]:
        result = (self.client.table("agent_runs")
                  .select("*,agent_run_steps(*)")
                  .eq("conversation_id", conversation_id)
                  .order("created_at", desc=True).limit(limit).execute())
        rows = result.data or []
        for row in rows:
            row["agent_run_steps"] = sorted(
                row.get("agent_run_steps") or [], key=lambda item: item.get("step_order", 0)
            )
        return rows

    def latest_handoff(self, conversation_id: str) -> dict[str, Any] | None:
        result = (self.client.table("conversation_handoffs").select("*")
                  .eq("conversation_id", conversation_id).order("created_at", desc=True)
                  .limit(1).execute())
        return result.data[0] if result.data else None

    def create_handoff(self, conversation_id: str, reason: str, summary: str) -> dict[str, Any]:
        current = self.latest_handoff(conversation_id)
        if current and current.get("status") == "open":
            return current
        return self.client.table("conversation_handoffs").insert({
            "conversation_id": conversation_id, "reason": reason, "summary": summary,
        }).execute().data[0]

    def claim_handoff(self, conversation_id: str, employee_id: str) -> None:
        now = datetime.now(timezone.utc).isoformat()
        self.client.table("conversation_handoffs").update({
            "status": "claimed", "claimed_by_employee_id": employee_id, "claimed_at": now,
        }).eq("conversation_id", conversation_id).eq("status", "open").execute()

    def resolve_handoff(self, conversation_id: str) -> None:
        self.client.table("conversation_handoffs").update({
            "status": "resolved", "resolved_at": datetime.now(timezone.utc).isoformat(),
        }).eq("conversation_id", conversation_id).in_("status", ["open", "claimed"]).execute()

    def create_interview(
        self, *, conversation_id: str, customer_id: str, company: str | None,
        scheduled_at: str | None, availability_note: str | None,
        employee_id: str | None = None,
    ) -> dict[str, Any]:
        return self.client.table("interview_appointments").insert({
            "customer_id": customer_id,
            "conversation_id": conversation_id,
            "company": company if company in {"murata", "daiwa"} else "other",
            "scheduled_at": scheduled_at,
            "availability_note": availability_note,
            "created_by_employee_id": employee_id,
        }).execute().data[0]

    def list_interviews(self, conversation_id: str) -> list[dict[str, Any]]:
        result = (self.client.table("interview_appointments").select("*")
                  .eq("conversation_id", conversation_id).order("created_at", desc=True).execute())
        return result.data or []

    def list_scheduled_interviews(self, limit: int, offset: int) -> list[dict[str, Any]]:
        result = (
            self.client.table("interview_appointments")
            .select(
                "id,conversation_id,scheduled_at,availability_note,company,"
                "customers(full_name,messenger_id),conversations!inner()"
            )
            .eq("status", "scheduled")
            .not_.in_("conversations.case_status", ["interviewed", "closed"])
            .order("scheduled_at", desc=True, nullsfirst=False)
            .order("id", desc=True)
            .range(offset, offset + limit - 1)
            .execute()
        )
        return result.data or []

    def list_cases_without_interview_details(self, limit: int) -> list[dict[str, Any]]:
        result = (
            self.client.table("conversations")
            .select("id,customers(full_name,messenger_id,preferred_company),interview_appointments()")
            .eq("case_status", "interview_scheduled")
            .is_("interview_appointments", "null")
            .order("updated_at", desc=True)
            .limit(limit)
            .execute()
        )
        return result.data or []

    def detail_by_session(self, session_id: str) -> dict[str, Any] | None:
        result = (
            self.client.table("conversations")
            .select("id")
            .eq("external_conversation_id", session_id)
            .limit(1)
            .execute()
        )
        if not result.data:
            return None
        return self.conversation_detail(str(result.data[0]["id"]))

    def messenger_state_by_session(self, session_id: str) -> dict[str, Any] | None:
        """Return only data required by the live Messenger screen.

        Do not load interviews or Agent runs here. Agent runs include complete
        prompts and traces and made the three-second UI poll unnecessarily
        expensive.
        """
        result = (
            self.client.table("conversations")
            .select(
                "id,customer_id,assigned_employee_id,platform,status,chat_mode,case_status,assigned_at,updated_at,"
                "customers(full_name,phone,email,preferred_company),"
                "conversation_job_contexts(job_openings(job_title,companies(company_code)))"
            )
            .eq("external_conversation_id", session_id)
            .eq("conversation_job_contexts.is_active", True)
            .limit(1)
            .execute()
        )
        if not result.data:
            return None
        conversation = result.data[0]
        conversation_id = str(conversation["id"])
        return {
            "conversation": conversation,
            "context": self.get_context(conversation_id),
            "messages": self.recent_messages(conversation_id, limit=100, include_trace=False),
        }

    def list_markers(self) -> list[dict[str, Any]]:
        rows = (
            self.client.table("conversations")
            .select("id,external_conversation_id,last_message_at,conversation_contexts(context_snapshot)")
            .filter("external_conversation_id", "not.is", "null")
            .execute()
            .data
            or []
        )
        items: list[dict[str, Any]] = []
        for row in rows:
            contexts = row.get("conversation_contexts") or []
            context = contexts[0] if isinstance(contexts, list) and contexts else contexts or {}
            snapshot = context.get("context_snapshot") or {}
            items.append({
                "conversation_id": row.get("id"),
                "session_id": row.get("external_conversation_id"),
                "last_message_at": row.get("last_message_at"),
                "markers": snapshot.get("markers") or {},
            })
        return items

    def append_consultant_reply(self, conversation_id: str, message: str) -> None:
        self.client.table("messages").insert({
            "conversation_id": conversation_id,
            "sender_type": "employee",
            "message": message,
            "metadata": {"source": "consultant-test-ui", "role": "assistant"},
        }).execute()

    def append_employee_message(
        self,
        conversation_id: str,
        message: str,
        metadata: dict[str, Any] | None = None,
    ) -> None:
        self.client.table("messages").insert({
            "conversation_id": conversation_id,
            "sender_type": "employee",
            "message": message,
            "metadata": {**(metadata or {}), "role": "assistant"},
        }).execute()

    def append_assistant_message(
        self, conversation_id: str, message: str, metadata: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        return self.client.table("messages").insert({
            "conversation_id": conversation_id,
            "sender_type": "ai",
            "message": message,
            "metadata": {**(metadata or {}), "role": "assistant"},
        }).execute().data[0]

    def append_customer_message(
        self, conversation_id: str, message: str, metadata: dict[str, Any] | None = None,
        external_message_id: str | None = None,
    ) -> dict[str, Any]:
        return self.client.table("messages").insert({
            "conversation_id": conversation_id,
            "sender_type": "customer",
            "message": message,
            "external_message_id": external_message_id,
            "metadata": {
                **(metadata or {}),
                "role": "user",
                "source": (metadata or {}).get("source", "messenger-test-ui"),
            },
        }).execute().data[0]

    def attach_to_latest_customer_message(
        self, conversation_id: str, attachment: dict[str, Any]
    ) -> None:
        result = (
            self.client.table("messages")
            .select("id,metadata")
            .eq("conversation_id", conversation_id)
            .eq("sender_type", "customer")
            .order("created_at", desc=True)
            .limit(1)
            .execute()
        )
        if result.data:
            row = result.data[0]
            metadata = {**(row.get("metadata") or {}), "attachment": attachment}
            self.client.table("messages").update({"metadata": metadata}).eq("id", row["id"]).execute()

    def list_cases(self, limit: int = 100, employee_id: str | None = None) -> list[dict[str, Any]]:
        query = self.client.table("conversations").select(
            "id,customer_id,assigned_employee_id,platform,workflow_step,status,chat_mode,case_status,assigned_at,closed_at,last_message_at,updated_at,customers(*)"
        )
        if employee_id:
            query = query.eq("assigned_employee_id", employee_id)
        result = query.order("updated_at", desc=True).limit(limit).execute()
        items: list[dict[str, Any]] = []
        for conversation in result.data or []:
            if employee_id and (
                conversation.get("status") == "closed"
                or conversation.get("case_status") == "closed"
            ):
                continue
            handoff = self.latest_handoff(str(conversation["id"]))
            if conversation.get("status") == "closed" or conversation.get("assigned_employee_id") or handoff:
                items.append({
                    **conversation,
                    "handoff": handoff or {},
                })
        return items
