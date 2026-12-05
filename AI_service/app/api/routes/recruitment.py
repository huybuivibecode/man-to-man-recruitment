from fastapi import APIRouter, Depends, HTTPException

from app.container import container
from app.repositories import RecruitmentRepository

router = APIRouter(prefix="/recruitment", tags=["recruitment"])
COMPANY_CODE_PATTERN = r"^[a-z0-9][a-z0-9_-]{0,99}$"


def get_recruitment_repository() -> RecruitmentRepository:
    return container.recruitment_repository


def require_company(repository: RecruitmentRepository, code: str) -> dict:
    company = repository.get_company(code)
    if company is None:
        raise HTTPException(status_code=422, detail="Công ty không có trong danh mục tuyển dụng")
    return company


@router.get("/companies")
def companies(repository: RecruitmentRepository = Depends(get_recruitment_repository)) -> dict:
    return {"items": repository.list_companies()}
