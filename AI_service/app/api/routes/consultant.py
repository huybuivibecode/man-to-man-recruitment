from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field

from app.api.dependencies import get_consultant_inbox, get_current_employee
from app.services import AuthPrincipal, ConsultantInboxService


router = APIRouter(prefix="/consultant", tags=["consultant"])


class ConsultantReply(BaseModel):
    message: str = Field(min_length=1, max_length=10_000)


class ClaimRequest(BaseModel):
    employee_id: str | None = None


class CaseStatusRequest(BaseModel):
    case_status: Literal["contacting", "interview_scheduled", "interviewed", "closed"]


def require_local_request(request: Request) -> None:
    host = request.client.host if request.client else ""
    if host not in {"127.0.0.1", "::1"}:
        raise HTTPException(status_code=403, detail="Local test console only")


@router.get("/employees", dependencies=[Depends(require_local_request)])
def employees(
    service: ConsultantInboxService = Depends(get_consultant_inbox),
    principal: AuthPrincipal = Depends(get_current_employee),
) -> list[dict[str, Any]]:
    rows = service.list_employees()
    return rows if principal.role == "admin" else [row for row in rows if row["id"] == principal.employee_id]


@router.get("/cases", dependencies=[Depends(require_local_request)])
def cases(
    limit: int = Query(default=100, ge=1, le=200),
    employee_id: str | None = Query(default=None),
    service: ConsultantInboxService = Depends(get_consultant_inbox),
    principal: AuthPrincipal = Depends(get_current_employee),
) -> list[dict[str, Any]]:
    selected_employee = employee_id if principal.role == "admin" else principal.employee_id
    return service.list_cases(limit, selected_employee)


@router.get("/inbox", dependencies=[Depends(require_local_request)])
def inbox(
    limit: int = Query(default=50, ge=1, le=100),
    service: ConsultantInboxService = Depends(get_consultant_inbox),
) -> list[dict[str, Any]]:
    return service.list_open_handoffs(limit)


@router.get("/chat-candidates")
def chat_candidates(
    limit: int = Query(default=100, ge=1, le=200),
    service: ConsultantInboxService = Depends(get_consultant_inbox),
) -> list[dict[str, Any]]:
    return service.list_chat_candidates(limit)


@router.get("/interviews")
def interviews(
    limit: int = Query(default=100, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    service: ConsultantInboxService = Depends(get_consultant_inbox),
) -> dict[str, Any]:
    return service.interview_calendar(limit, offset)


@router.get("/conversations/{conversation_id}", dependencies=[Depends(require_local_request)])
def conversation(
    conversation_id: str,
    service: ConsultantInboxService = Depends(get_consultant_inbox),
) -> dict[str, Any]:
    try:
        return service.get_conversation(conversation_id)
    except LookupError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error


@router.post("/conversations/{conversation_id}/claim", dependencies=[Depends(require_local_request)])
def claim(conversation_id: str, request: ClaimRequest, service: ConsultantInboxService = Depends(get_consultant_inbox), principal: AuthPrincipal = Depends(get_current_employee)) -> dict[str, Any]:
    try:
        employee_id = request.employee_id if principal.role == "admin" and request.employee_id else principal.employee_id
        return service.claim(conversation_id, employee_id)
    except LookupError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except ValueError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error


@router.patch("/conversations/{conversation_id}/case-status", dependencies=[Depends(require_local_request)])
def update_case_status(conversation_id: str, request: CaseStatusRequest, service: ConsultantInboxService = Depends(get_consultant_inbox), principal: AuthPrincipal = Depends(get_current_employee)) -> dict[str, str]:
    try:
        return service.update_case_status(conversation_id, request.case_status, principal.employee_id, principal.role)
    except LookupError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error


@router.post("/conversations/{conversation_id}/reply", dependencies=[Depends(require_local_request)])
def reply(
    conversation_id: str,
    request: ConsultantReply,
    service: ConsultantInboxService = Depends(get_consultant_inbox),
    principal: AuthPrincipal = Depends(get_current_employee),
) -> dict[str, str]:
    try:
        return service.reply(conversation_id, request.message, principal.employee_id, principal.role)
    except LookupError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
