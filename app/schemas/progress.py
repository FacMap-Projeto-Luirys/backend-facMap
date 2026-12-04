from datetime import datetime

from pydantic import BaseModel, field_validator

MAX_ITEMS = 300
MAX_KEY = 300


class ProgressUpdate(BaseModel):
    # {"c1": true, "pdi:Git e GitHub": true}. Itens desmarcados podem vir como false ou não vir.
    checklist: dict[str, bool]

    @field_validator("checklist")
    @classmethod
    def only_checked(cls, value: dict[str, bool]) -> dict[str, bool]:
        checked = {key: True for key, done in value.items() if done}
        if len(checked) > MAX_ITEMS:
            raise ValueError(f"No máximo {MAX_ITEMS} itens marcados.")
        if any(not key.strip() or len(key) > MAX_KEY for key in checked):
            raise ValueError(f"Cada item precisa ter de 1 a {MAX_KEY} caracteres.")
        return checked


class ProgressResponse(BaseModel):
    checklist: dict[str, bool]
    # null quando o aluno ainda não salvou nada: o frontend usa isso para mandar o que estava só no navegador.
    updated_at: datetime | None
