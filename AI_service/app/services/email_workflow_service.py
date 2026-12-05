from __future__ import annotations

import hashlib
from typing import Any

from app.repositories import EmailCandidateRepository
from app.services.cv_text_service import CVTextService
from app.services.email_service import EmailService
from app.services.llm_service import LLMService
from app.services.prompt_service import PromptService
from app.services.r2_storage_service import R2StorageService


class EmailWorkflowService:
    """Coordinates Gmail -> CV extraction -> isolated five-table persistence -> reply."""

    def __init__(self, email: EmailService, r2: R2StorageService, cv_text: CVTextService,
                 repository: EmailCandidateRepository, llm: LLMService,
                 prompts: PromptService) -> None:
        self.email, self.r2, self.cv_text = email, r2, cv_text
        self.repository, self.llm, self.prompts = repository, llm, prompts

    def sync_unread(self, max_results: int = 10) -> dict[str, Any]:
        summary: dict[str, Any] = {"found": 0, "processed": 0, "skipped": 0, "failed": 0, "items": []}
        ids = self.email.list_unread_ids(max_results)
        summary["found"] = len(ids)
        for message_id in ids:
            try:
                item = self.process_message(message_id)
                summary["items"].append(item)
                summary["skipped" if item.get("skipped") else "processed"] += 1
            except Exception as error:
                summary["failed"] += 1
                summary["items"].append({"gmail_message_id": message_id, "status": "failed", "error": str(error)})
        return summary

    def process_message(self, message_id: str, *, send_reply: bool = True) -> dict[str, Any]:
        message = self.email.get_message(message_id)
        result_meta = {"gmail_message_id": message_id, "sender_email": message["sender_email"],
                       "subject": message["subject"], "received_at": message.get("received_at")}
        if not message["sender_email"]:
            raise ValueError("Email không có địa chỉ người gửi hợp lệ")
        cv_files = [item for item in message["attachments"] if self.cv_text.is_cv(item["filename"], item["content_type"])]
        classification = self.llm.generate_json(self.prompts.load("email_application_check"), {
            "subject": message["subject"], "body": message["body_text"],
            "attachments": [item["filename"] for item in message["attachments"]],
        })
        if not classification.get("is_job_application"):
            return {**result_meta, "status": "not_application", "skipped": True}
        if not cv_files:
            return {**result_meta, "status": "missing_cv", "skipped": True}

        cv = cv_files[0]
        file_hash = hashlib.sha256(cv["content"]).hexdigest()
        duplicate = self.repository.get_cv_by_hash(file_hash)
        if duplicate:
            self._mark_read_best_effort(message_id)
            return {**result_meta, "id_cv": duplicate["id_cv"], "status": "duplicate", "skipped": True}

        cv_text = self.cv_text.extract(cv["filename"], cv["content"])
        extracted = self.llm.generate_json(self.prompts.load("email_cv_extract"), {
            "cv_text": cv_text[:50000], "email_body": message["body_text"],
            "sender_email": message["sender_email"], "file_name": cv["filename"],
        })
        extracted_email = str((extracted.get("candidate") or {}).get("email") or message["sender_email"]).strip().lower()
        candidate = self.repository.get_or_create_candidate(extracted_email)
        id_cv = self.repository.next_cv_id()
        storage = self.r2.upload_cv(id_cv, cv["filename"], cv["content"], cv["content_type"])
        stored = self.repository.create_cv({
            "id_cv": id_cv, "candidate_id": candidate["candidate_id"],
            "version": self.repository.next_version(candidate["candidate_id"]),
            "file_name": cv["filename"], "file_url": f"r2://{storage['bucket']}/{storage['key']}",
            "file_hash": file_hash,
            "content_raw": f"EMAIL:\n{message['body_text']}\n\nCV:\n{cv_text}",
            "upload_source": "Email",
        })
        self.repository.add_skills(id_cv, self._rows(extracted.get("skills"), ("skill_name", "category", "description_sk")))
        self.repository.add_education(id_cv, self._rows(extracted.get("education"), ("school_name", "major", "degree", "period", "description_ed")))
        self.repository.add_experience(id_cv, self._rows(extracted.get("experience"), ("company_name", "position", "period", "description_ex")))

        if send_reply:
            draft = self.llm.generate_json(self.prompts.load("email_response"), {
                "recipient_name": message["sender_name"] or extracted_email,
                "sender_email": extracted_email, "subject": message["subject"], "has_cv": True,
                "received_fields": ["candidate", "skills", "education", "experience"],
            }, temperature=0.2)
            self.email.send(message["sender_email"], str(draft["subject"]), str(draft["body"]), message["thread_id"])
        self._mark_read_best_effort(message_id)
        return {**result_meta, "id_cv": stored["id_cv"], "status": "stored", "replied": send_reply}

    def list_applications(self, limit: int = 100) -> list[dict[str, Any]]:
        return self.repository.list_cvs(limit)

    def get_application(self, id_cv: str) -> dict[str, Any] | None:
        return self.repository.get_cv_detail(id_cv)

    def get_original_cv(self, id_cv: str) -> tuple[str, dict[str, Any]]:
        row = self.repository.get_cv_file(id_cv)
        if not row or not row.get("file_url"):
            raise LookupError("Không tìm thấy tệp CV gốc")
        return row["file_name"], self.r2.get_cv(id_cv, row["file_url"])

    def _mark_read_best_effort(self, message_id: str) -> bool:
        try:
            self.email.mark_read(message_id)
            return True
        except Exception:
            return False

    @staticmethod
    def _rows(value: Any, keys: tuple[str, ...]) -> list[dict[str, Any]]:
        if not isinstance(value, list):
            return []
        return [{key: row.get(key) for key in keys} for row in value if isinstance(row, dict)]
