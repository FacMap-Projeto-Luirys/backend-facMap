from datetime import datetime
from typing import Literal, get_args

from pydantic import BaseModel, Field, field_validator

# "facape": oportunidade do catálogo da FACAPE; "mercado": estágio da lista de vagas (fictícias) do frontend.
JobSource = Literal["facape", "mercado"]
JOB_SOURCES: tuple[str, ...] = get_args(JobSource)


class SavedJobData(BaseModel):
    """O que a lista de vagas salvas mostra."""

    title: str = Field(min_length=1, max_length=300)
    company: str | None = Field(default=None, max_length=200)
    location: str | None = Field(default=None, max_length=200)
    url: str | None = Field(default=None, max_length=2000)
    description: str | None = Field(default=None, max_length=2000)

    @field_validator("url")
    @classmethod
    def http_only(cls, value: str | None) -> str | None:
        # O link vira um <a href> no frontend: só http(s), nada de javascript:.
        if value and not value.lower().startswith(("https://", "http://")):
            raise ValueError("O link da vaga precisa começar com http:// ou https://.")
        return value or None


class SavedJobResponse(SavedJobData):
    source: JobSource
    job_id: str
    saved_at: datetime
