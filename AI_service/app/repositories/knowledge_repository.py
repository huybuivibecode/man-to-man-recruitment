from __future__ import annotations

from typing import Any

from supabase import Client


class KnowledgeRepository:
    def __init__(self, client: Client) -> None:
        self.client = client

    def similarity_search(
        self,
        embedding: list[float],
        company: str | None,
        top_k: int,
        threshold: float,
        company_id: str | None = None,
        job_opening_id: str | None = None,
    ) -> list[dict[str, Any]]:
        params: dict[str, Any] = {
            "query_embedding": embedding,
            "match_threshold": threshold,
            "match_count": top_k,
        }
        if company in {"murata", "daiwa"}:
            params["filter_company"] = company
        if company_id:
            params["filter_company_id"] = company_id
        if job_opening_id:
            params["filter_job_opening_id"] = job_opening_id
        # Không được retry không có filter: lỗi RPC không phải là lý do hợp lệ để
        # trộn tài liệu Murata và Daiwa vào cùng một câu trả lời.
        return self.client.rpc("match_knowledge_chunks", params).execute().data or []

    def upsert_document(self, file_path: str, payload: dict[str, Any]) -> str:
        existing = (
            self.client.table("knowledge_documents")
            .select("id")
            .eq("file_path", file_path)
            .limit(1)
            .execute()
        )
        if existing.data:
            document_id = str(existing.data[0]["id"])
            self.client.table("knowledge_documents").update(payload).eq(
                "id", document_id
            ).execute()
            return document_id
        return str(self.client.table("knowledge_documents").insert(payload).execute().data[0]["id"])

    def current_document_id(
        self, file_path: str, content_hash: str, chunk_ids: set[str]
    ) -> str | None:
        """Trả document ID khi nội dung và toàn bộ chunk đã tồn tại đầy đủ."""
        existing = (
            self.client.table("knowledge_documents")
            .select("id,content_hash")
            .eq("file_path", file_path)
            .limit(1)
            .execute()
        )
        if not existing.data or existing.data[0].get("content_hash") != content_hash:
            return None
        document_id = str(existing.data[0]["id"])
        rows = (
            self.client.table("knowledge_chunks")
            .select("chunk_id")
            .eq("document_id", document_id)
            .execute()
            .data
            or []
        )
        stored_ids = {str(row.get("chunk_id")) for row in rows}
        return document_id if stored_ids == chunk_ids else None

    def replace_chunks(self, document_id: str, chunks: list[dict[str, Any]]) -> None:
        self.client.table("knowledge_chunks").delete().eq("document_id", document_id).execute()
        if chunks:
            self.client.table("knowledge_chunks").insert(chunks).execute()

    def list_documents(self) -> list[dict[str, Any]]:
        documents = (
            self.client.table("knowledge_documents")
            .select("*")
            .order("updated_at", desc=True)
            .execute()
            .data
            or []
        )
        chunks = self.client.table("knowledge_chunks").select("document_id").execute().data or []
        counts: dict[str, int] = {}
        for chunk in chunks:
            key = str(chunk.get("document_id"))
            counts[key] = counts.get(key, 0) + 1
        for document in documents:
            document["chunk_count"] = counts.get(str(document.get("id")), 0)
        return documents

    def list_document_chunks(self, document_id: str, offset: int, limit: int) -> dict[str, Any]:
        result = (
            self.client.table("knowledge_chunks")
            .select("chunk_id,chunk_content,section_title:metadata->>section_title", count="exact")
            .eq("document_id", document_id)
            .order("metadata->chunk_index", nullsfirst=False)
            .order("chunk_id")
            .range(offset, offset + limit - 1)
            .execute()
        )
        if not result.count:
            document = self.client.table("knowledge_documents").select("id").eq("id", document_id).limit(1).execute()
            if not document.data:
                raise LookupError("Không tìm thấy tài liệu")
        return {"items": result.data or [], "total": result.count or 0}

    def delete_document(self, document_id: str) -> None:
        self.client.table("knowledge_documents").delete().eq("id", document_id).execute()
