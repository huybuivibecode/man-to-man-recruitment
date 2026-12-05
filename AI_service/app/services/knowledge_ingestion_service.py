from __future__ import annotations

import hashlib
from collections import defaultdict
from pathlib import Path
from collections.abc import Callable

from app.repositories import KnowledgeRepository, RecruitmentRepository
from app.services.chunking_service import DocumentChunk, chunk_file, chunk_knowledge_directory
from app.services.llm_service import LLMService


class KnowledgeIngestionService:
    """Chunks, embeds and atomically replaces each knowledge document."""

    def __init__(
        self,
        repository: KnowledgeRepository,
        llm: LLMService,
        embedding_model: str,
        project_root: Path,
        recruitment: RecruitmentRepository | None = None,
    ) -> None:
        self.repository = repository
        self.llm = llm
        self.embedding_model = embedding_model
        self.project_root = project_root
        self.recruitment = recruitment

    def _sync_recruitment_scope(self, first: DocumentChunk) -> dict[str, str | None]:
        """Tạo liên kết city → company → job cho JD; bỏ qua tài liệu không phải JD."""
        metadata = first.metadata
        if metadata.get("updated_by") and metadata.get("upload_scope"):
            company = self.recruitment.get_company(first.company) if self.recruitment and first.company != "all" else None
            if first.company != "all" and (not company or str(company["id"]) != metadata.get("company_id")):
                raise ValueError("Tài liệu cập nhật từ web cần thuộc một công ty trong danh mục")
            return {
                "scope_type": "company" if company else "global",
                "company_id": str(company["id"]) if company else None,
                "location_id": None,
                "job_opening_id": None,
            }
        if not self.recruitment or first.document_type != "job_description":
            return {"scope_type": "company", "company_id": None,
                    "location_id": None, "job_opening_id": None}
        required = ("company_code", "company_name", "city", "location_code", "job_code")
        if any(not metadata.get(field) for field in required):
            raise ValueError(f"JD {first.source_file} thiếu metadata phạm vi: {required}")
        company = self.recruitment.upsert_company(
            str(metadata["company_code"]), str(metadata["company_name"])
        )
        location = self.recruitment.upsert_location(
            location_code=str(metadata["location_code"]),
            city=str(metadata["city"]),
            industrial_zone=(str(metadata["industrial_zone"])
                             if metadata.get("industrial_zone") else None),
            address=(str(metadata["location_raw"])
                     if metadata.get("location_raw") else None),
        )
        position = str(
            metadata.get("job_title") or metadata.get("position") or "việc làm"
        ).replace("-", " ").strip()
        job = self.recruitment.upsert_job_opening(
            company_id=str(company["id"]),
            location_id=str(location["id"]),
            job_code=str(metadata["job_code"]),
            job_title=position[:255],
            description=first.title,
        )
        return {"scope_type": "job", "company_id": str(company["id"]),
                "location_id": str(location["id"]), "job_opening_id": str(job["id"])}

    def ingest(self, knowledge_dir: Path, dry_run: bool = False) -> dict[str, int]:
        chunks = chunk_knowledge_directory(knowledge_dir)
        grouped: dict[str, list[DocumentChunk]] = defaultdict(list)
        for chunk in chunks:
            grouped[chunk.source_file].append(chunk)
        if dry_run:
            return {"documents": len(grouped), "chunks": len(chunks)}

        loaded = 0
        skipped_documents = 0
        for source_file, document_chunks in grouped.items():
            source_path = knowledge_dir / source_file
            first = document_chunks[0]
            scope = self._sync_recruitment_scope(first)
            relative_path = source_path.relative_to(self.project_root).as_posix()
            content_hash = hashlib.sha256(source_path.read_bytes()).hexdigest()
            current_id = self.repository.current_document_id(
                relative_path,
                content_hash,
                {chunk.chunk_id for chunk in document_chunks},
            )
            if current_id:
                loaded += len(document_chunks)
                skipped_documents += 1
                continue
            document_id = self.repository.upsert_document(
                relative_path,
                {
                    "title": first.title,
                    "company": first.company,
                    "document_type": first.document_type,
                    "file_path": relative_path,
                    "content_hash": content_hash,
                    **scope,
                },
            )
            vectors = self.llm.embed_many(
                [chunk.content for chunk in document_chunks],
                self.embedding_model,
                "RETRIEVAL_DOCUMENT",
            )
            rows = []
            for chunk, vector in zip(document_chunks, vectors, strict=True):
                rows.append(
                    {
                        "document_id": document_id,
                        "chunk_id": chunk.chunk_id,
                        "chunk_content": chunk.content,
                        "embedding": vector,
                        "metadata": chunk.metadata,
                    }
                )
            self.repository.replace_chunks(document_id, rows)
            loaded += len(rows)
        return {"documents": len(grouped), "chunks": loaded,
                "skipped_documents": skipped_documents}

    def ingest_file(
        self,
        file_path: Path,
        progress: Callable[[int, int, str], None] | None = None,
    ) -> dict[str, int | str]:
        """Chunk, embed and replace one document while reporting per-chunk progress."""
        chunks = chunk_file(file_path)
        if not chunks:
            raise ValueError("Tài liệu không tạo được chunk nào")
        first = chunks[0]
        scope = self._sync_recruitment_scope(first)
        relative_path = file_path.relative_to(self.project_root).as_posix()
        document_id = self.repository.upsert_document(
            relative_path,
            {
                "title": first.title,
                "company": first.company,
                "document_type": first.document_type,
                "file_path": relative_path,
                "content_hash": hashlib.sha256(file_path.read_bytes()).hexdigest(),
                **scope,
            },
        )
        total = len(chunks)
        if progress:
            progress(0, total, f"Đang tạo embedding cho {total} chunk")
        vectors = self.llm.embed_many(
            [chunk.content for chunk in chunks],
            self.embedding_model,
            "RETRIEVAL_DOCUMENT",
        )
        rows = []
        for index, (chunk, vector) in enumerate(zip(chunks, vectors, strict=True), start=1):
            if progress:
                progress(index - 1, total, f"Đang tạo embedding {index}/{total}")
            rows.append(
                {
                    "document_id": document_id,
                    "chunk_id": chunk.chunk_id,
                    "chunk_content": chunk.content,
                    "embedding": vector,
                    "metadata": chunk.metadata,
                }
            )
            if progress:
                progress(index, total, f"Đã tạo embedding {index}/{total}")
        self.repository.replace_chunks(document_id, rows)
        return {"document_id": document_id, "documents": 1, "chunks": total}
