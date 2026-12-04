"""
Estágios em tecnologia de outros sites, pela API da Adzuna (https://developer.adzuna.com).

A busca roda aqui no backend, para a chave da Adzuna não ir para o navegador, e o resultado fica em
memória por algumas horas, porque o plano gratuito da Adzuna limita o número de requisições.

A Adzuna devolve estágios de todas as áreas: o filtro de tecnologia é feito aqui, pelo título e pela
categoria da vaga (e, na descrição, só por termos que não deixam dúvida).
"""

import asyncio
import html
import logging
import re
import time
import unicodedata
from datetime import datetime, timezone
from typing import Any

import httpx

from app.core.config import get_settings

logger = logging.getLogger("facmap")

SEARCH_URL = "https://api.adzuna.com/v1/api/jobs/br/search/1"
CACHE_SECONDS = 6 * 60 * 60
MAX_JOBS = 60

# A Adzuna junta as palavras de what_or com OU: com e sem acento, para não depender de como a vaga foi escrita.
INTERNSHIP_TERMS = "estágio estagio estagiário estagiario estagiária estagiaria"
# Petrolina e Juazeiro (BA), as cidades da FACAPE e da vizinhança.
REGION_CITIES = ("petrolina", "juazeiro")


def normalize(text: str) -> str:
    """Minúsculas e sem acentos."""
    text = unicodedata.normalize("NFD", text.lower())
    return "".join(c for c in text if unicodedata.category(c) != "Mn")


def clean(text: str | None) -> str:
    """A Adzuna às vezes destaca o termo buscado com <strong>: tira as tags e as entidades HTML."""
    text = re.sub(r"<[^>]+>", " ", text or "")
    return re.sub(r"\s+", " ", html.unescape(text)).strip()


def _words(*terms: str) -> re.Pattern[str]:
    return re.compile(r"(?<![a-z0-9])(" + "|".join(terms) + r")(?![a-z0-9])")


INTERNSHIP = re.compile(r"(?<![a-z0-9])estagi")  # estágio, estagiário, estagiária
# Termos de tecnologia no título (já sem acentos). Evita palavras soltas que aparecem em outras áreas:
# "dados" (proteção de dados), "redes" (redes sociais), "suporte" (ao cliente), "data" (de início),
# "desenvolvimento" (treinamento e desenvolvimento, no RH).
TECH_TITLE = _words(
    r"ti", r"t\.i\.?", r"tecnologia da informacao", r"informatica", r"computacao", r"ciencia da computacao",
    r"sistemas de informacao", r"analise de sistemas", r"analista de sistemas", r"engenharia de software",
    r"software", r"desenvolvimento de (sistemas|software|aplicacoes|aplicativos)", r"desenvolvedor[a]?",
    r"programacao", r"programador[a]?", r"dev", r"devops",
    r"front[- ]?end", r"back[- ]?end", r"full[- ]?stack", r"web", r"mobile", r"android", r"ios",
    r"ciencia de dados", r"analise de dados", r"engenharia de dados", r"banco de dados", r"big data",
    r"data science", r"data analytics", r"bi", r"business intelligence", r"power bi",
    r"machine learning", r"inteligencia artificial", r"ia", r"python", r"java", r"javascript", r"typescript",
    r"react", r"node(\.js)?", r"sql", r"php", r"c#", r"\.net", r"redes de computadores", r"redes(?! sociais)",
    r"infraestrutura de ti", r"suporte (tecnico|de ti|em ti)", r"help ?desk", r"service desk", r"cloud",
    r"seguranca da informacao", r"ciberseguranca", r"cybersecurity", r"qa", r"testes? de software", r"ux", r"ui",
)
# Na descrição, só o curso pedido: uma linguagem citada como diferencial (ex.: "Python é diferencial" num
# estágio administrativo) não faz da vaga uma vaga de tecnologia.
TECH_DESCRIPTION = _words(
    r"ciencia da computacao", r"engenharia da computacao", r"sistemas de informacao", r"engenharia de software",
    r"analise e desenvolvimento de sistemas", r"desenvolvimento de software",
)
REMOTE = _words(r"remoto", r"remota", r"home office", r"home-office", r"teletrabalho", r"100% online", r"anywhere")


def is_tech(job: dict[str, Any]) -> bool:
    category = job.get("category") or {}
    if category.get("tag") == "it-jobs" or re.search(r"\b(ti|it)\b", normalize(category.get("label") or "")):
        return True
    if TECH_TITLE.search(normalize(clean(job.get("title")))):
        return True
    return bool(TECH_DESCRIPTION.search(normalize(clean(job.get("description")))))


def to_job(job: dict[str, Any]) -> dict[str, Any]:
    location = job.get("location") or {}
    place = normalize(" ".join([location.get("display_name") or "", *(location.get("area") or [])]))
    text = normalize(f"{clean(job.get('title'))} {clean(job.get('description'))} {location.get('display_name') or ''}")
    return {
        "id": str(job.get("id")),
        "title": clean(job.get("title")),
        "company": clean((job.get("company") or {}).get("display_name")) or None,
        "location": clean(location.get("display_name")) or None,
        "description": clean(job.get("description")),
        # A candidatura passa pela Adzuna (os termos de uso pedem o link dela, não o do anunciante).
        "url": job.get("redirect_url"),
        "created": job.get("created"),
        "remote": bool(REMOTE.search(text)),
        "regional": any(city in place for city in REGION_CITIES),
    }


def _describe(e: Exception) -> str:
    """Erro para o log sem a URL da requisição, que leva a app_key da Adzuna."""
    if isinstance(e, httpx.HTTPStatusError):
        return f"HTTP {e.response.status_code}"
    return type(e).__name__


def _client() -> httpx.AsyncClient:
    return httpx.AsyncClient(timeout=8.0, headers={"Accept": "application/json"})


async def _search(client: httpx.AsyncClient, **params: Any) -> list[dict[str, Any]]:
    settings = get_settings()
    query = {
        "app_id": settings.adzuna_app_id,
        "app_key": settings.adzuna_app_key,
        "what_or": INTERNSHIP_TERMS,
        "results_per_page": 50,
        "sort_by": "date",
        "content-type": "application/json",
        **params,
    }
    res = await client.get(SEARCH_URL, params=query)
    res.raise_for_status()
    return res.json().get("results") or []


async def _fetch() -> list[dict[str, Any]]:
    async with _client() as client:

        async def technology() -> list[dict[str, Any]]:
            # Primeiro só na categoria de TI; se a Adzuna recusar a categoria, busca sem ela (o filtro daqui garante a área).
            try:
                return await _search(client, category="it-jobs", max_days_old=45)
            except httpx.HTTPStatusError as e:
                if e.response.status_code not in (400, 404):
                    raise
                return await _search(client, max_days_old=45)

        async def region() -> list[dict[str, Any]]:
            # Petrolina tem poucas vagas: a busca da região é separada para elas não sumirem entre as do país inteiro.
            try:
                return await _search(client, where="Petrolina", max_days_old=60)
            except httpx.HTTPError as e:
                logger.warning("Adzuna: busca da região falhou (%s)", _describe(e))
                return []

        national, regional = await asyncio.gather(technology(), region())

    seen: set[str] = set()
    jobs = []
    for raw in [*regional, *national]:
        key = str(raw.get("id"))
        if key in seen or not raw.get("redirect_url"):
            continue
        seen.add(key)
        if INTERNSHIP.search(normalize(clean(raw.get("title")))) and is_tech(raw):
            jobs.append(to_job(raw))

    # Da região primeiro; depois as mais novas.
    jobs.sort(key=lambda j: j["created"] or "", reverse=True)
    jobs.sort(key=lambda j: not j["regional"])
    return jobs[:MAX_JOBS]


_cache: dict[str, Any] = {"at": 0.0, "fetched_at": None, "jobs": None}


def is_configured() -> bool:
    settings = get_settings()
    return bool(settings.adzuna_app_id and settings.adzuna_app_key)


async def internships() -> tuple[list[dict[str, Any]], datetime]:
    """Estágios em tecnologia, do cache se tiver menos de CACHE_SECONDS. Falhou e há cache antigo? Usa o antigo."""
    if _cache["jobs"] is not None and time.monotonic() - _cache["at"] < CACHE_SECONDS:
        return _cache["jobs"], _cache["fetched_at"]
    try:
        jobs = await _fetch()
    except (httpx.HTTPError, ValueError) as e:
        logger.error("Adzuna: falha ao buscar vagas (%s)", _describe(e))
        if _cache["jobs"] is not None:
            return _cache["jobs"], _cache["fetched_at"]
        raise
    _cache.update(at=time.monotonic(), fetched_at=datetime.now(timezone.utc), jobs=jobs)
    return jobs, _cache["fetched_at"]
