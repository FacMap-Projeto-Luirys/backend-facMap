import httpx
from fastapi import APIRouter, HTTPException, Response, status

from app.schemas.jobs import ExternalJobsResponse
from app.services import jobs

router = APIRouter(prefix="/jobs", tags=["Jobs"])

# A página de vagas é pública. Para visitantes não gastarem o limite da chave da Adzuna, a resposta fica
# 1 hora na CDN (na Vercel, s-maxage) e, depois disso, ainda é servida enquanto a CDN busca a nova. Atrás da
# CDN, o service guarda a lista em memória por 6 horas.
CACHE_CONTROL = "public, max-age=300, s-maxage=3600, stale-while-revalidate=21600"


@router.get("/internships", response_model=ExternalJobsResponse)
async def internships(response: Response):
    """Estágios em tecnologia de outros sites (Adzuna). Pública: aparece na página de vagas da landing."""
    if not jobs.is_configured():
        return ExternalJobsResponse(configured=False)
    try:
        found, fetched_at = await jobs.internships()
    except (httpx.HTTPError, ValueError):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Não foi possível buscar as vagas agora. Tente novamente em instantes.",
        )
    response.headers["Cache-Control"] = CACHE_CONTROL
    return ExternalJobsResponse(configured=True, fetched_at=fetched_at, jobs=found)
