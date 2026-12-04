import json

from fastapi import APIRouter
from sqlalchemy.exc import IntegrityError

from app.core.deps import CurrentUser
from app.database import DbSession
from app.models import Progress
from app.schemas.progress import ProgressResponse, ProgressUpdate

router = APIRouter(prefix="/progress", tags=["Progress"])


@router.get("", response_model=ProgressResponse)
def get_progress(user: CurrentUser, db: DbSession):
    """Itens que o aluno marcou na trilha. Sem nada salvo ainda: checklist vazio e updated_at null."""
    row = db.get(Progress, user.id)
    if row is None:
        return ProgressResponse(checklist={}, updated_at=None)
    return ProgressResponse(checklist=json.loads(row.checklist), updated_at=row.updated_at)


@router.put("", response_model=ProgressResponse)
def save_progress(data: ProgressUpdate, user: CurrentUser, db: DbSession):
    """Substitui o progresso salvo pelo que o navegador mandou (a lista inteira, a cada mudança)."""
    payload = json.dumps(data.checklist, ensure_ascii=False)
    row = db.get(Progress, user.id)
    if row is None:
        row = Progress(user_id=user.id, checklist=payload)
        db.add(row)
        try:
            db.commit()
        except IntegrityError:
            # Duas abas salvaram ao mesmo tempo e a outra criou a linha primeiro: atualiza a dela.
            db.rollback()
            row = db.get(Progress, user.id)
            row.checklist = payload
            db.commit()
    else:
        row.checklist = payload
        db.commit()
    return ProgressResponse(checklist=data.checklist, updated_at=row.updated_at)
