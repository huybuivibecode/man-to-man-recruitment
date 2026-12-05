from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app.api.dependencies import get_current_employee, get_test_user_service
from app.api.routes.recruitment import COMPANY_CODE_PATTERN, get_recruitment_repository, require_company
from app.repositories import RecruitmentRepository
from app.services import AuthPrincipal, TestUserService
from app.utils.web_chat import is_web_chat


router = APIRouter(prefix="/test-users", tags=["test-users"])


class CreateTestUserRequest(BaseModel):
    full_name: str = Field(min_length=1, max_length=255)
    phone: str | None = Field(default=None, max_length=20)
    email: str | None = Field(default=None, max_length=320)
    preferred_company: str | None = Field(default=None, pattern=COMPANY_CODE_PATTERN)


@router.get("")
def list_users(service: TestUserService = Depends(get_test_user_service),
               principal: AuthPrincipal = Depends(get_current_employee)) -> list[dict[str, Any]]:
    return service.list(include_web=principal.role != "tester")


@router.post("")
def create_user(
    request: CreateTestUserRequest,
    service: TestUserService = Depends(get_test_user_service),
    repository: RecruitmentRepository = Depends(get_recruitment_repository),
) -> dict[str, Any]:
    if request.preferred_company and request.preferred_company not in {"needs_advice", "other"}:
        require_company(repository, request.preferred_company)
    return service.create(request.model_dump())


@router.get("/{session_id}/history")
def history(session_id: str, service: TestUserService = Depends(get_test_user_service),
            principal: AuthPrincipal = Depends(get_current_employee)) -> dict[str, Any]:
    if principal.role == "tester" and is_web_chat(session_id):
        raise HTTPException(status_code=403, detail="Hội thoại web thuộc Console tư vấn viên")
    return service.history(session_id)
