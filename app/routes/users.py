from fastapi import APIRouter, HTTPException, status

from app.core.deps import CurrentUser
from app.core.security import hash_password, verify_password
from app.database import DbSession
from app.schemas.user import PasswordChange, UserResponse, UserUpdate

router = APIRouter(prefix="/users", tags=["Users"])


@router.get("/me", response_model=UserResponse)
def me(user: CurrentUser):
    """Rota protegida: devolve o usuário dono do token."""
    return user


@router.patch("/me", response_model=UserResponse)
def update_me(data: UserUpdate, user: CurrentUser, db: DbSession):
    """Atualiza os dados da conta (tela de configurações)."""
    user.name = data.name
    db.commit()
    return user


@router.post("/me/password", status_code=status.HTTP_204_NO_CONTENT)
def change_password(data: PasswordChange, user: CurrentUser, db: DbSession):
    """Troca a senha, conferindo a atual.

    Senha atual errada responde 400, não 401: o frontend trata 401 como sessão expirada e desloga.
    """
    if not verify_password(data.current_password, user.hashed_password):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="A senha atual está incorreta.")
    if data.new_password == data.current_password:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="A nova senha precisa ser diferente da atual.")
    user.hashed_password = hash_password(data.new_password)
    db.commit()
