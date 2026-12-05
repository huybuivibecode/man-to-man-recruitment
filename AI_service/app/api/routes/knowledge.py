from fastapi import APIRouter, Depends, HTTPException, Path, Query
from pydantic import BaseModel, Field

from app.container import container
from app.api.dependencies import get_current_employee
from app.api.routes.recruitment import COMPANY_CODE_PATTERN, get_recruitment_repository, require_company
from app.repositories import RecruitmentRepository
from app.services import AuthPrincipal


router = APIRouter(prefix="/knowledge", tags=["knowledge"])


class KnowledgeDocumentRequest(BaseModel):
    title: str = Field(min_length=3, max_length=255)
    company: str = Field(pattern=COMPANY_CODE_PATTERN)
    document_type: str = Field(min_length=2, max_length=100)
    content: str = Field(min_length=20, max_length=500_000)
    source_name: str | None = Field(default=None, max_length=255)
    actor_name: str = Field(default="Nhân viên", min_length=2, max_length=100)


@router.get("/documents")
def list_documents() -> dict:
    return {"items": container.knowledge_admin_service.list_documents()}


@router.get("/documents/{document_id}/chunks")
def list_document_chunks(
    document_id: str = Path(min_length=1, max_length=255),
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=12, ge=1, le=50),
) -> dict:
    try:
        return container.knowledge_admin_service.list_document_chunks(document_id, offset, limit)
    except LookupError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error


@router.post("/documents", status_code=202)
def create_document(
    request: KnowledgeDocumentRequest,
    principal: AuthPrincipal = Depends(get_current_employee),
    repository: RecruitmentRepository = Depends(get_recruitment_repository),
) -> dict:
    payload = request.model_dump()
    payload["actor_name"] = principal.full_name
    if request.company != "all":
        payload["company_id"] = str(require_company(repository, request.company)["id"])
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
