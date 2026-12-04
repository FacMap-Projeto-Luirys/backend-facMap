import json
from typing import Annotated

from fastapi import APIRouter, HTTPException, Path, status
from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError

from app.core.deps import CurrentUser
from app.database import DbSession
from app.models import SavedJob
from app.schemas.saved_jobs import JOB_SOURCES, JobSource, SavedJobData, SavedJobResponse

router = APIRouter(prefix="/saved-jobs", tags=["Saved jobs"])

MAX_SAVED = 100
JobId = Annotated[str, Path(min_length=1, max_length=100)]


def _to_response(row: SavedJob) -> SavedJobResponse:
    return SavedJobResponse(source=row.source, job_id=row.job_id, saved_at=row.created_at, **json.loads(row.data))


def _current(user_id: int):
    """Vagas do aluno com uma origem que ainda existe: as da Adzuna, salvas antes de ela sair do app, ficam de fora."""
    return (SavedJob.user_id == user_id, SavedJob.source.in_(JOB_SOURCES))


def _find(db: DbSession, user_id: int, source: str, job_id: str) -> SavedJob | None:
    return db.scalar(
        select(SavedJob).where(SavedJob.user_id == user_id, SavedJob.source == source, SavedJob.job_id == job_id)
    )


@router.get("", response_model=list[SavedJobResponse])
def list_saved(user: CurrentUser, db: DbSession):
    """Vagas salvas pelo aluno, da mais recente para a mais antiga."""
    rows = db.scalars(
        select(SavedJob).where(*_current(user.id)).order_by(SavedJob.created_at.desc(), SavedJob.id.desc())
    ).all()
    return [_to_response(r) for r in rows]


@router.put("/{source}/{job_id}", response_model=SavedJobResponse)
def save_job(source: JobSource, job_id: JobId, data: SavedJobData, user: CurrentUser, db: DbSession):
    """Salva a vaga (ou atualiza os dados de uma já salva). Repetir o pedido não duplica."""
    payload = data.model_dump_json()
    row = _find(db, user.id, source, job_id)
    if row is not None:
        row.data = payload
        db.commit()
        return _to_response(row)

    count = db.scalar(select(func.count()).select_from(SavedJob).where(*_current(user.id)))
    if count >= MAX_SAVED:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Você já tem {MAX_SAVED} vagas salvas. Remova alguma para salvar outra.",
        )
    row = SavedJob(user_id=user.id, source=source, job_id=job_id, data=payload)
    db.add(row)
    try:
        db.commit()
    except IntegrityError:
        # Outro clique salvou a mesma vaga ao mesmo tempo: fica a que já está no banco.
        db.rollback()
        row = _find(db, user.id, source, job_id)
    return _to_response(row)


@router.delete("/{source}/{job_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_job(source: JobSource, job_id: JobId, user: CurrentUser, db: DbSession):
    """Tira a vaga das salvas. Se ela já não estava salva, responde 204 do mesmo jeito."""
    db.execute(
        delete(SavedJob).where(SavedJob.user_id == user.id, SavedJob.source == source, SavedJob.job_id == job_id)
    )
    db.commit()
