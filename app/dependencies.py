from fastapi import Depends, Header, HTTPException, Request, status
from jose import JWTError, jwt
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.database import get_db
from app.models.identity import AnonymousProfile, User

settings = get_settings()


async def get_current_user(
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> User | None:
    auth_header = request.headers.get("Authorization")
    if not auth_header or not auth_header.startswith("Bearer "):
        return None
    token = auth_header.removeprefix("Bearer ")
    try:
        payload = jwt.decode(
            token, settings.secret_key, algorithms=[settings.jwt_algorithm]
        )
        user_id = payload.get("sub")
        if not user_id:
            return None
    except JWTError:
        return None

    result = await db.execute(select(User).where(User.id == user_id))
    return result.scalar_one_or_none()


async def require_user(
    user: User | None = Depends(get_current_user),
) -> User:
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required.",
        )
    return user


async def get_ghost(
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> AnonymousProfile | None:
    ghost_id = request.headers.get("X-Ghost-ID")
    if not ghost_id:
        return None
    result = await db.execute(
        select(AnonymousProfile).where(AnonymousProfile.ghost_id == ghost_id)
    )
    return result.scalar_one_or_none()


async def require_ghost(
    ghost: AnonymousProfile | None = Depends(get_ghost),
) -> AnonymousProfile:
    if not ghost:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="X-Ghost-ID header required.",
        )
    return ghost
