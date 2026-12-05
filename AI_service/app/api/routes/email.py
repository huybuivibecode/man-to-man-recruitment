from urllib.parse import quote

from botocore.exceptions import BotoCoreError, ClientError
from fastapi import APIRouter, HTTPException, Path, Query
from fastapi.responses import StreamingResponse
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


@router.get("/applications/{application_id}/file")
def original_cv(application_id: str, download: bool = False) -> StreamingResponse:
    try:
        filename, stored = container.email_workflow_service.get_original_cv(application_id)
    except LookupError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except ClientError as error:
        if error.response.get("Error", {}).get("Code") in {"NoSuchKey", "404"}:
            raise HTTPException(status_code=404, detail="Không tìm thấy tệp CV gốc") from error
        raise HTTPException(status_code=502, detail="Không thể đọc tệp CV gốc") from error
    except BotoCoreError as error:
        raise HTTPException(status_code=502, detail="Không thể kết nối kho CV gốc") from error

    is_pdf = filename.lower().endswith(".pdf")
    disposition = "inline" if is_pdf and not download else "attachment"
    body = stored["Body"]

    def content():
        try:
            yield from body.iter_chunks(chunk_size=64 * 1024)
        finally:
            body.close()

    return StreamingResponse(content(), media_type="application/pdf" if is_pdf else "application/octet-stream",
                             headers={"Content-Disposition": f"{disposition}; filename*=UTF-8''{quote(filename, safe='')}",
                                      "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"})


@router.post("/sync")
def sync_email(request: EmailSyncRequest) -> dict:
    try:
        return container.email_workflow_service.sync_unread(request.max_results)
    except Exception as error:
        raise HTTPException(status_code=502, detail=f"Không thể đồng bộ Gmail: {error}") from error


@router.post("/sync/{gmail_message_id}")
def sync_one_email(gmail_message_id: str = Path(pattern=r"^[A-Za-z0-9_-]{1,128}$")) -> dict:
    try:
        return container.email_workflow_service.process_message(gmail_message_id)
    except Exception as error:
        raise HTTPException(status_code=502, detail=f"Không thể xử lý email: {error}") from error
