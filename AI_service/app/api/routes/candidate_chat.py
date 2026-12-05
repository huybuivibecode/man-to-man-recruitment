from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field

from app.container import container
from app.services.candidate_chat_service import CandidateChatService, SESSION_AGE
from app.utils.web_chat import WebChatConflict


COOKIE = "recruitment_candidate_chat"


def _disable_cache(response: Response) -> None:
    response.headers["Cache-Control"] = "no-store"


router = APIRouter(prefix="/web-chat", tags=["web-chat"], dependencies=[Depends(_disable_cache)])


class CandidateMessage(BaseModel):
    message: str = Field(min_length=1, max_length=2000)
    message_id: UUID


def _service() -> CandidateChatService:
    return container.candidate_chat_service


def _session(request: Request, service: CandidateChatService = Depends(_service)) -> str:
    session_id = service.session_id(request.cookies.get(COOKIE))
    if not session_id:
        raise HTTPException(status_code=409, detail="Phiên chat đã hết hạn. Hãy tải lại trang để tiếp tục.")
    return session_id


def _set_session_cookie(request: Request, response: Response, service: CandidateChatService) -> None:
    response.set_cookie(COOKIE, service.new_token(), max_age=SESSION_AGE, path="/api/v1/web-chat",
                        httponly=True, secure=request.url.scheme == "https", samesite="strict")


@router.get("")
def state(request: Request, response: Response, service: CandidateChatService = Depends(_service)) -> dict:
    session_id = service.session_id(request.cookies.get(COOKIE))
    if not session_id:
        _set_session_cookie(request, response, service)
    return service.state(session_id)


@router.post("/new")
def new_chat(request: Request, response: Response, service: CandidateChatService = Depends(_service)) -> dict:
    _set_session_cookie(request, response, service)
    return service.state(None)


@router.post("/messages")
def send(message: CandidateMessage, session_id: str = Depends(_session), service: CandidateChatService = Depends(_service)) -> dict:
    try:
        return service.send(session_id, message.message, message.message_id)
    except WebChatConflict as error:
        raise HTTPException(status_code=409, detail=str(error)) from error


@router.post("/handoff")
def handoff(session_id: str = Depends(_session), service: CandidateChatService = Depends(_service)) -> dict:
    try:
        return service.request_consultant(session_id)
    except WebChatConflict as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
