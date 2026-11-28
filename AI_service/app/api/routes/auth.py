from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field

from app.api.dependencies import get_current_employee
from app.container import container
from app.services import AuthPrincipal, SESSION_COOKIE


router = APIRouter(prefix="/auth", tags=["auth"])


class LoginRequest(BaseModel):
    login: str = Field(min_length=1, max_length=320)
    password: str = Field(min_length=1, max_length=256)


@router.post("/login")
def login(request: LoginRequest, response: Response) -> dict:
    try:
        principal, token = container.auth_service.login(request.login, request.password)
    except ValueError as error:
        raise HTTPException(status_code=401, detail=str(error)) from error
    response.set_cookie(
        SESSION_COOKIE,
        token,
        max_age=container.settings.auth_session_hours * 3600,
        httponly=True,
        samesite="strict",
        secure=False,
        path="/",
    )
    return principal.to_dict()


@router.post("/logout")
def logout(response: Response) -> dict[str, bool]:
    response.delete_cookie(SESSION_COOKIE, path="/")
    return {"logged_out": True}


@router.get("/me")
def me(principal: AuthPrincipal = Depends(get_current_employee)) -> dict[str, str]:
    return principal.to_dict()
