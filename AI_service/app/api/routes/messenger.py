from datetime import datetime
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from app.api.dependencies import get_messenger_service
from app.services import MessengerService
from app.utils.web_chat import is_web_chat


router = APIRouter(prefix="/messenger", tags=["messenger"])


def require_local_request(request: Request) -> None:
    host = request.client.host if request.client else ""
    if host not in {"127.0.0.1", "::1"}:
        raise HTTPException(status_code=403, detail="Local test console only")


class Attachment(BaseModel):
    name: str = Field(max_length=255)
    mime_type: str = Field(max_length=100)
    data_url: str


class MessengerSendRequest(BaseModel):
    session_id: str = Field(min_length=1, max_length=255)
    message: str = Field(default="", max_length=10_000)
    attachment: Attachment | None = None


class BulkMessengerSendRequest(BaseModel):
    session_ids: list[str] = Field(min_length=1, max_length=100)
    message: str = Field(min_length=1, max_length=5_000)


class ConversationMarkersRequest(BaseModel):
    starred: bool | None = None
    unread: bool | None = None
    priority: Literal["normal", "high", "urgent"] | None = None
    follow_up_at: datetime | None = None


@router.get("/{session_id}/state", dependencies=[Depends(require_local_request)])
def state(session_id: str, service: MessengerService = Depends(get_messenger_service)) -> dict[str, Any]:
    return service.state(session_id)


@router.get("/markers/all", dependencies=[Depends(require_local_request)])
def markers(service: MessengerService = Depends(get_messenger_service)) -> dict[str, Any]:
    return {"items": service.list_markers()}


@router.patch("/{session_id}/markers", dependencies=[Depends(require_local_request)])
def update_markers(
    session_id: str,
    request: ConversationMarkersRequest,
    service: MessengerService = Depends(get_messenger_service),
) -> dict[str, Any]:
    changes = request.model_dump(exclude_unset=True, mode="json")
    if not changes:
        raise HTTPException(status_code=400, detail="Không có dấu hội thoại cần cập nhật")
    return service.update_markers(session_id, changes)


@router.post("/send", dependencies=[Depends(require_local_request)])
def send(request: MessengerSendRequest, service: MessengerService = Depends(get_messenger_service)) -> dict[str, Any]:
    if is_web_chat(request.session_id):
        raise HTTPException(status_code=403, detail="Tin nhắn ứng viên web được gửi từ trang chat của ứng viên")
    try:
        attachment = request.attachment.model_dump() if request.attachment else None
        return service.send(request.session_id, request.message, attachment)
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error


@router.post("/bulk-send", dependencies=[Depends(require_local_request)])
def bulk_send(
    request: BulkMessengerSendRequest,
    service: MessengerService = Depends(get_messenger_service),
) -> dict[str, Any]:
    try:
        return service.bulk_send(request.session_ids, request.message)
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
