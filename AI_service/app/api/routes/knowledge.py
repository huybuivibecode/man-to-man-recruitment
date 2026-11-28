from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field, field_validator

from app.container import container
from app.api.dependencies import get_current_employee
from app.services import AuthPrincipal


router = APIRouter(prefix="/knowledge", tags=["knowledge"])


class KnowledgeDocumentRequest(BaseModel):
    title: str = Field(min_length=3, max_length=255)
    company: str
    document_type: str = Field(min_length=2, max_length=100)
    content: str = Field(min_length=20, max_length=500_000)
    source_name: str | None = Field(default=None, max_length=255)
    actor_name: str = Field(default="Nhân viên", min_length=2, max_length=100)

    @field_validator("company")
    @classmethod
    def validate_company(cls, value: str) -> str:
        normalized = value.strip().lower()
        if normalized not in {"all", "murata", "daiwa"}:
            raise ValueError("company phải là all, murata hoặc daiwa")
        return normalized


@router.get("/documents")
def list_documents() -> dict:
    return {"items": container.knowledge_admin_service.list_documents()}


@router.post("/documents", status_code=202)
def create_document(request: KnowledgeDocumentRequest, principal: AuthPrincipal = Depends(get_current_employee)) -> dict:
    payload = request.model_dump()
    payload["actor_name"] = principal.full_name
    job_id = container.knowledge_admin_service.create_job(**payload)
    return {"job_id": job_id, "status": "queued"}


@router.get("/jobs")
def list_jobs(limit: int = Query(default=20, ge=1, le=100)) -> dict:
    return {"items": container.knowledge_admin_service.recent_jobs(limit)}


@router.get("/jobs/{job_id}")
def get_job(job_id: str) -> dict:
    job = container.knowledge_admin_service.get_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Không tìm thấy tiến trình")
    return job
