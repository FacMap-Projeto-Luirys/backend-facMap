from datetime import datetime

from sqlalchemy import ForeignKey, Index, Integer, Text, text
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base
from app.models.types import UTCDateTime, utcnow


class SavedJob(Base):
    """Vaga que o aluno salvou: uma oportunidade da FACAPE ou um estágio do mercado (Adzuna).

    `data` guarda em JSON (texto) o que a lista de salvas mostra: título, empresa, local, link e o começo da
    descrição. A vaga da Adzuna sai da busca depois de algumas semanas, e a salva continua aparecendo.
    """

    __tablename__ = "saved_jobs"
    __table_args__ = (Index("saved_jobs_userId_source_jobId_key", "userId", "source", "jobId", unique=True),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(
        "userId",
        Integer,
        ForeignKey("users.id", name="saved_jobs_userId_fkey", ondelete="CASCADE", onupdate="CASCADE"),
    )
    source: Mapped[str] = mapped_column(Text)  # "facape" ou "adzuna"
    job_id: Mapped[str] = mapped_column("jobId", Text)
    data: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        "createdAt", UTCDateTime, default=utcnow, server_default=text("CURRENT_TIMESTAMP")
    )
