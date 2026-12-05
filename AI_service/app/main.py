from pathlib import Path
from urllib.parse import urlencode

from fastapi import Depends, FastAPI, Request
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles

from app.api.dependencies import require_roles
from app.api.routes import auth_router, candidate_chat_router, chat_router, consultant_router, email_router, facebook_webhook_router, health_router, knowledge_router, messenger_router, recruitment_router, test_users_router
from app.config import get_settings
from app.container import container
from app.services import SESSION_COOKIE


settings = get_settings()
app = FastAPI(title=settings.app_name, version="1.0.0")

PAGE_ROLES = {
    "messenger.html": {"recruiter", "admin"},
    "consultant-v2.html": {"recruiter", "admin"},
    "consultant.html": {"recruiter", "admin"},
    "candidate.html": {"recruiter", "admin"},
    "email.html": {"recruiter", "admin"},
    "agent-trace.html": {"tester", "admin"},
    "knowledge.html": {"tester", "admin"},
}


def _home_for_role(role: str) -> str:
    return "/ui/agent-trace.html" if role == "tester" else "/ui/messenger.html"


@app.middleware("http")
async def protect_ui(request: Request, call_next):
    path = request.url.path
    if path == "/" or path in {"/ui", "/ui/", "/ui/index.html"}:
        principal = container.auth_service.authenticate_token(request.cookies.get(SESSION_COOKIE))
        return RedirectResponse(url=_home_for_role(principal.role) if principal else "/ui/login.html")
    if path.startswith("/ui/") and path.endswith(".html") and path not in {"/ui/login.html", "/ui/trace.html"}:
        principal = container.auth_service.authenticate_token(request.cookies.get(SESSION_COOKIE))
        if not principal:
            next_path = f"{path}?{request.url.query}" if request.url.query else path
            return RedirectResponse(url="/ui/login.html?" + urlencode({"next": next_path}))
        page = path.rsplit("/", 1)[-1]
        allowed = PAGE_ROLES.get(page)
        if allowed and principal.role not in allowed:
            return RedirectResponse(url=_home_for_role(principal.role))
    return await call_next(request)


@app.middleware("http")
async def disable_workspace_cache(request: Request, call_next):
    response = await call_next(request)
    path = request.url.path
    if path.startswith("/ui"):
        response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
        response.headers["Pragma"] = "no-cache"
        response.headers["Expires"] = "0"
    elif path.startswith(("/api/v1/messenger/", "/api/v1/consultant/", "/api/v1/test-users")):
        response.headers["Cache-Control"] = "private, no-store"
    return response


app.include_router(health_router)
app.include_router(auth_router, prefix="/api/v1")
app.include_router(candidate_chat_router, prefix="/api/v1")
app.include_router(chat_router, prefix="/api/v1", dependencies=[Depends(require_roles("tester", "admin"))])
app.include_router(consultant_router, prefix="/api/v1", dependencies=[Depends(require_roles("recruiter", "admin"))])
app.include_router(messenger_router, prefix="/api/v1", dependencies=[Depends(require_roles("recruiter", "admin"))])
app.include_router(test_users_router, prefix="/api/v1", dependencies=[Depends(require_roles("recruiter", "tester", "admin"))])
app.include_router(recruitment_router, prefix="/api/v1", dependencies=[Depends(require_roles("recruiter", "tester", "admin"))])
app.include_router(facebook_webhook_router, prefix="/api/v1")
app.include_router(email_router, prefix="/api/v1", dependencies=[Depends(require_roles("recruiter", "admin"))])
app.include_router(knowledge_router, prefix="/api/v1", dependencies=[Depends(require_roles("tester", "admin"))])

STATIC_DIR = Path(__file__).resolve().parent / "static"
app.mount("/ui", StaticFiles(directory=STATIC_DIR, html=True), name="ui")


def run() -> None:
    import uvicorn

    uvicorn.run("app.main:app", host=settings.app_host, port=settings.app_port, reload=settings.debug)


if __name__ == "__main__":
    run()
