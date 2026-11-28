from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

from app.container import container


router = APIRouter(prefix="/email", tags=["email"])


class EmailSyncRequest(BaseModel):
    max_results: int = Field(default=10, ge=1, le=50)


@router.get("/applications")
def list_applications(limit: int = Query(default=100, ge=1, le=500)) -> dict:
    return {"items": container.email_workflow_service.list_applications(limit)}


@router.get("/applications/{application_id}")
def get_application(application_id: str) -> dict:
    item = container.email_workflow_service.get_application(application_id)
    if not item:
        raise HTTPException(status_code=404, detail="Không tìm thấy email ứng tuyển")
    return item


@router.post("/sync")
def sync_email(request: EmailSyncRequest) -> dict:
    try:
        return container.email_workflow_service.sync_unread(request.max_results)
    except Exception as error:
        raise HTTPException(status_code=502, detail=f"Không thể đồng bộ Gmail: {error}") from error


@router.post("/sync/{gmail_message_id}")
def sync_one_email(gmail_message_id: str) -> dict:
    try:
        return container.email_workflow_service.process_message(gmail_message_id)
    except Exception as error:
        raise HTTPException(status_code=502, detail=f"Không thể xử lý email: {error}") from error
