import httpx
from fastapi import APIRouter, HTTPException, status

from app.core.deps import CurrentUser
from app.schemas.jobs import ExternalJobsResponse
from app.services import jobs

router = APIRouter(prefix="/jobs", tags=["Jobs"])


@router.get("/internships", response_model=ExternalJobsResponse)
async def internships(_: CurrentUser):
    """Estágios em tecnologia de outros sites (Adzuna). Só para logados, para não gastar o limite da chave."""
    if not jobs.is_configured():
        return ExternalJobsResponse(configured=False)
    try:
        found, fetched_at = await jobs.internships()
    except (httpx.HTTPError, ValueError):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Não foi possível buscar as vagas agora. Tente novamente em instantes.",
        )
    return ExternalJobsResponse(configured=True, fetched_at=fetched_at, jobs=found)
