from typing import Any, Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from app.api.dependencies import get_test_user_service
from app.services import TestUserService


router = APIRouter(prefix="/test-users", tags=["test-users"])


class CreateTestUserRequest(BaseModel):
    full_name: str = Field(min_length=1, max_length=255)
    phone: str | None = Field(default=None, max_length=20)
    email: str | None = Field(default=None, max_length=320)
    preferred_company: Literal["murata", "daiwa", "needs_advice", "other"] | None = None


@router.get("")
def list_users(service: TestUserService = Depends(get_test_user_service)) -> list[dict[str, Any]]:
    return service.list()


@router.post("")
def create_user(request: CreateTestUserRequest, service: TestUserService = Depends(get_test_user_service)) -> dict[str, Any]:
    return service.create(request.model_dump())


@router.get("/{session_id}/history")
def history(session_id: str, service: TestUserService = Depends(get_test_user_service)) -> dict[str, Any]:
    return service.history(session_id)
