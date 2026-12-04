from datetime import datetime

from pydantic import BaseModel


class ExternalJob(BaseModel):
    id: str
    title: str
    company: str | None
    location: str | None
    state: str | None = None  # para o filtro por estado
    description: str
    url: str
    created: datetime | None
    remote: bool
    regional: bool


class ExternalJobsResponse(BaseModel):
    # false quando a chave da Adzuna não foi configurada: o frontend esconde a lista e mostra um aviso.
    configured: bool
    fetched_at: datetime | None = None
    jobs: list[ExternalJob] = []
