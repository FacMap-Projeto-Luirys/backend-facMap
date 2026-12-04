from datetime import datetime

from sqlalchemy import ForeignKey, Integer, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base
from app.models.types import UTCDateTime, utcnow


class Progress(Base):
    """O que o aluno já marcou na trilha (tarefas da semana e etapas do PDI): uma linha por usuário.

    `checklist` guarda JSON em texto, só com os itens marcados: {"c1": true, "pdi:Git e GitHub": true}.
    """

    __tablename__ = "progress"

    user_id: Mapped[int] = mapped_column(
        "userId",
        Integer,
        ForeignKey("users.id", name="progress_userId_fkey", ondelete="CASCADE", onupdate="CASCADE"),
        primary_key=True,
    )
    checklist: Mapped[str] = mapped_column(Text)
    updated_at: Mapped[datetime] = mapped_column("updatedAt", UTCDateTime, default=utcnow, onupdate=utcnow)
