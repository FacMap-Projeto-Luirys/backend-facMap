"""
Estágios em tecnologia de outros sites, pela API da Adzuna (https://developer.adzuna.com).

A busca roda aqui no backend, para a chave da Adzuna não ir para o navegador, e o resultado fica em
memória por algumas horas, porque o plano gratuito da Adzuna limita o número de requisições.

A Adzuna devolve estágios de todas as áreas: o filtro de tecnologia é feito aqui, pelo título e pelo
curso pedido na descrição. A categoria de TI da Adzuna sozinha não basta, porque ela também traz estágios
de Direito, Compras ou Psicologia em empresas de tecnologia.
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

SEARCH_URL = "https://api.adzuna.com/v1/api/jobs/br/search/{page}"
CACHE_SECONDS = 6 * 60 * 60
PAGE_SIZE = 50
MAX_JOBS = 100

# A Adzuna junta as palavras de what_or com OU: com e sem acento, para não depender de como a vaga foi escrita.
INTERNSHIP_TERMS = "estágio estagio estagiário estagiario estagiária estagiaria"
# Petrolina e Juazeiro (BA), as cidades da FACAPE e da vizinhança: um raio de 25 km de Petrolina cobre as duas.
REGION_CITIES = ("petrolina", "juazeiro")
REGION_CENTER = "Petrolina"
REGION_KM = 25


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
    r"ti", r"t\.i\.?", r"it", r"tecnologia da informacao", r"information technology", r"informatica", r"computacao", r"ciencia da computacao",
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


# Palavras do título que também aparecem fora da tecnologia ("suporte" ao cliente, "infraestrutura" de obras,
# "sistemas" de gestão): só contam quando a própria Adzuna pôs a vaga na categoria de TI.
TECH_TITLE_IN_IT = _words(r"tecnologia", r"infraestrutura", r"suporte", r"sistemas", r"dados", r"soc")


def is_tech(job: dict[str, Any]) -> bool:
    """Tecnologia no título; ou o curso pedido na descrição; ou, na categoria de TI, uma palavra mais ampla no título.

    A categoria sozinha não basta, nem um termo de TI solto na descrição: as duas coisas aparecem em estágios
    de Direito ou de Engenharia Civil que citam o "software" usado na empresa.
    """
    title = normalize(clean(job.get("title")))
    if TECH_TITLE.search(title):
        return True
    if TECH_DESCRIPTION.search(normalize(clean(job.get("description")))):
        return True
    category = job.get("category") or {}
    in_it = category.get("tag") == "it-jobs" or re.search(r"\b(ti|it)\b", normalize(category.get("label") or ""))
    return bool(in_it and TECH_TITLE_IN_IT.search(title))


def state_of(location: dict[str, Any]) -> str | None:
    """A Adzuna manda location.area como ["Brasil", região, estado, cidade, ...]; o estado vem às vezes como "Estado de X"."""
    area = location.get("area") or []
    if len(area) < 3 or not area[2]:
        return None
    return re.sub(r"^estado d[aeo]s? ", "", clean(area[2]), flags=re.IGNORECASE) or None


def to_job(job: dict[str, Any]) -> dict[str, Any]:
    location = job.get("location") or {}
    place = normalize(" ".join([location.get("display_name") or "", *(location.get("area") or [])]))
    text = normalize(f"{clean(job.get('title'))} {clean(job.get('description'))} {location.get('display_name') or ''}")
    return {
        "id": str(job.get("id")),
        "title": clean(job.get("title")),
        "company": clean((job.get("company") or {}).get("display_name")) or None,
        "location": clean(location.get("display_name")) or None,
        "state": state_of(location),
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


async def _search(client: httpx.AsyncClient, page: int = 1, **params: Any) -> list[dict[str, Any]]:
    settings = get_settings()
    query = {
        "app_id": settings.adzuna_app_id,
        "app_key": settings.adzuna_app_key,
        "what_or": INTERNSHIP_TERMS,
        "results_per_page": PAGE_SIZE,
        "sort_by": "date",
        "content-type": "application/json",
        **params,
    }
    res = await client.get(SEARCH_URL.format(page=page), params=query)
    res.raise_for_status()
    return res.json().get("results") or []


async def _fetch() -> list[dict[str, Any]]:
    async with _client() as client:

        async def technology() -> list[dict[str, Any]]:
            # Primeiro só na categoria de TI; se a Adzuna recusar a categoria, busca sem ela (o filtro daqui garante a área).
            params: dict[str, Any] = {"category": "it-jobs", "max_days_old": 45}
            try:
                first = await _search(client, **params)
            except httpx.HTTPStatusError as e:
                if e.response.status_code not in (400, 404):
                    raise
                params.pop("category")
                first = await _search(client, **params)
            if len(first) < PAGE_SIZE:
                return first
            # Página cheia: busca mais uma. Se ela falhar, fica só com a primeira.
            try:
                return [*first, *await _search(client, page=2, **params)]
            except httpx.HTTPError as e:
                logger.warning("Adzuna: página 2 falhou (%s)", _describe(e))
                return first

        async def region() -> list[dict[str, Any]]:
            # A região tem poucas vagas: a busca dela é separada para elas não sumirem entre as do país inteiro.
            try:
                return await _search(client, where=REGION_CENTER, distance=REGION_KM, max_days_old=60)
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
