from app.agents import RecruitmentReActAgent
from app.container import container
from fastapi import Depends, HTTPException, Request

from app.services import AuthPrincipal, ConsultantInboxService, FacebookMessengerService, MessengerService, SESSION_COOKIE, TestUserService


def get_agent() -> RecruitmentReActAgent:
    return container.agent


def get_consultant_inbox() -> ConsultantInboxService:
    return container.consultant_inbox_service


def get_test_user_service() -> TestUserService:
    return container.test_user_service


def get_messenger_service() -> MessengerService:
    return container.messenger_service


def get_facebook_messenger() -> FacebookMessengerService:
    return container.facebook_messenger_service


def get_current_employee(request: Request) -> AuthPrincipal:
    principal = container.auth_service.authenticate_token(request.cookies.get(SESSION_COOKIE))
    if not principal:
        raise HTTPException(status_code=401, detail="Bạn cần đăng nhập")
    return principal


def require_roles(*allowed_roles: str):
    def dependency(principal: AuthPrincipal = Depends(get_current_employee)) -> AuthPrincipal:
        if principal.role not in allowed_roles:
            raise HTTPException(status_code=403, detail="Bạn không có quyền thực hiện thao tác này")
        return principal
    return dependency
