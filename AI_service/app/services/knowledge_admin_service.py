from __future__ import annotations

import re
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import yaml

from app.database.sync import synchronized_database_io
from app.repositories import KnowledgeRepository
from app.services.knowledge_ingestion_service import KnowledgeIngestionService


class KnowledgeAdminService:
    """Owns employee-authored knowledge files and background ingestion jobs."""

    def __init__(
        self,
        repository: KnowledgeRepository,
        ingestion: KnowledgeIngestionService,
        knowledge_dir: Path,
    ) -> None:
        self.repository = repository
        self.ingestion = ingestion
        self.knowledge_dir = knowledge_dir
        self._jobs: dict[str, dict[str, Any]] = {}
        self._lock = threading.Lock()

    @staticmethod
    def _slug(value: str) -> str:
        value = value.lower().strip()
        value = re.sub(r"[^a-z0-9]+", "-", value).strip("-")
        return value[:70] or f"tai-lieu-{uuid.uuid4().hex[:8]}"

    def list_documents(self) -> list[dict[str, Any]]:
        return self.repository.list_documents()

    @synchronized_database_io
    def list_document_chunks(self, document_id: str, offset: int, limit: int) -> dict[str, Any]:
        return self.repository.list_document_chunks(document_id, offset, limit)

    def create_job(
        self,
        *,
        title: str,
        company: str,
        document_type: str,
        content: str,
        source_name: str | None,
        actor_name: str,
        company_id: str | None = None,
    ) -> str:
        job_id = uuid.uuid4().hex
        now = datetime.now(timezone.utc).isoformat()
        with self._lock:
            self._jobs[job_id] = {
                "id": job_id,
                "status": "queued",
                "phase": "queued",
                "message": "Đang chờ xử lý",
                "progress": 0,
                "processed_chunks": 0,
                "total_chunks": 0,
                "title": title,
                "actor_name": actor_name,
                "created_at": now,
                "updated_at": now,
            }
        file_stem = self._slug(Path(source_name or title).stem)
        if company not in {"all", "murata", "daiwa"}:
            file_stem = f"{company}-{file_stem}"
        file_path = self.knowledge_dir / f"employee-{file_stem}.md"
        metadata = {
            "doc_id": f"employee-{file_stem}",
            "company": company,
            "doc_type": document_type,
            "updated_by": actor_name,
            "company_id": company_id,
            "upload_scope": "global" if company == "all" else "company",
        }
        body = content.strip()
        if not re.search(r"^#\s+", body, re.MULTILINE):
            body = f"# {title}\n\n{body}"
        file_text = f"---\n{yaml.safe_dump(metadata, allow_unicode=True, sort_keys=False)}---\n{body}\n"
        self.knowledge_dir.mkdir(parents=True, exist_ok=True)
        file_path.write_text(file_text, encoding="utf-8")
        threading.Thread(
            target=self._run_job,
            args=(job_id, file_path),
            daemon=True,
            name=f"knowledge-ingest-{job_id[:8]}",
        ).start()
        return job_id

    def _update(self, job_id: str, **changes: Any) -> None:
        changes["updated_at"] = datetime.now(timezone.utc).isoformat()
        with self._lock:
            self._jobs[job_id].update(changes)

    def _run_job(self, job_id: str, file_path: Path) -> None:
        try:
            self._update(job_id, status="running", phase="chunking", message="Đang chia tài liệu thành chunk", progress=8)

            def on_progress(done: int, total: int, message: str) -> None:
                percent = 15 + int((done / max(total, 1)) * 75)
                self._update(
                    job_id,
                    phase="embedding",
                    message=message,
                    progress=percent,
                    processed_chunks=done,
                    total_chunks=total,
                )

            result = self.ingestion.ingest_file(file_path, on_progress)
            self._update(job_id, phase="database", message="Đã lưu vector vào kho RAG", progress=96)
            self._update(job_id, status="completed", phase="completed", message="Cập nhật Knowledge Base thành công", progress=100, result=result)
        except Exception as error:
            self._update(job_id, status="failed", phase="failed", message="Cập nhật thất bại", error=str(error))

    def get_job(self, job_id: str) -> dict[str, Any] | None:
        with self._lock:
            job = self._jobs.get(job_id)
            return dict(job) if job else None

    def recent_jobs(self, limit: int = 20) -> list[dict[str, Any]]:
        with self._lock:
            jobs = [dict(item) for item in self._jobs.values()]
        return sorted(jobs, key=lambda item: item["created_at"], reverse=True)[:limit]
