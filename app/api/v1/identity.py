import random
import uuid
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.dependencies import get_current_user, get_ghost, require_user
from app.models.identity import AnonymousProfile, User, VerificationCode
from app.models.workspace import Board, Note, Upvote
from app.schemas.identity import (
    GhostGenerateResponse,
    GhostProfileResponse,
    LogoutRequest,
    MigrateGhostDataRequest,
    OTPVerifyRequest,
    OTPVerifyResponse,
    OTPSendRequest,
    OTPSendResponse,
    UserProfileResponse,
    UserProfileUpdate,
    AnonymousBoardSummary,
    TokenPair,
    UserData,
)
from app.services.auth import create_access_token, create_refresh_token, decode_token

router = APIRouter(tags=["identity"])


@router.post(
    "/identity/ghost/generate/",
    response_model=GhostGenerateResponse,
    status_code=status.HTTP_201_CREATED,
)
async def generate_ghost(db: AsyncSession = Depends(get_db)):
    ghost = AnonymousProfile(ghost_id=uuid.uuid4())
    db.add(ghost)
    await db.flush()
    return GhostGenerateResponse(
        ghost_id=str(ghost.ghost_id), detail="Ghost identity created."
    )


@router.get("/identity/ghost/me/", response_model=GhostProfileResponse)
async def ghost_profile(
    ghost: AnonymousProfile | None = Depends(get_ghost),
    db: AsyncSession = Depends(get_db),
):
    if not ghost:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Ghost ID required.",
        )
    result = await db.execute(
        select(Board).where(
            Board.creator_ghost_id == ghost.ghost_id,
            Board.is_soft_deleted == False,
        )
    )
    boards = result.scalars().all()
    return GhostProfileResponse(
        ghost_id=str(ghost.ghost_id),
        is_pro=ghost.is_pro,
        created_at=ghost.created_at.isoformat() if ghost.created_at else "",
        board_count=len(boards),
        board_limit=None if ghost.is_pro else 2,
        is_soft_deleted=ghost.is_soft_deleted,
        has_account=ghost.user_id is not None,
    )


@router.post("/identity/ghost/migrate/")
async def migrate_ghost_data(
    body: MigrateGhostDataRequest,
    user: User = Depends(require_user),
    db: AsyncSession = Depends(get_db),
):
    source = await db.execute(
        select(AnonymousProfile).where(
            AnonymousProfile.ghost_id == body.source_ghost_id
        )
    )
    source_ghost = source.scalar_one_or_none()
    if not source_ghost:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Ghost profile not found.",
        )

    target_result = await db.execute(
        select(AnonymousProfile).where(AnonymousProfile.user_id == user.id)
    )
    target_ghost = target_result.scalar_one_or_none()
    if not target_ghost:
        target_ghost = source_ghost

    if source_ghost != target_ghost:
        from sqlalchemy import update as sql_update

        await db.execute(
            sql_update(Board)
            .where(Board.creator_ghost_id == source_ghost.ghost_id)
            .values(creator_ghost_id=target_ghost.ghost_id)
        )
        await db.execute(
            sql_update(Note)
            .where(Note.creator_ghost_id == source_ghost.ghost_id)
            .values(creator_ghost_id=target_ghost.ghost_id)
        )
        await db.execute(
            sql_update(Upvote)
            .where(Upvote.ghost_id == source_ghost.ghost_id)
            .values(ghost_id=target_ghost.ghost_id)
        )

    target_ghost.user_id = user.id
    db.add(target_ghost)
    await db.flush()
    return {"detail": "Data migrated successfully."}


@router.post("/identity/otp-send/", response_model=OTPSendResponse)
async def send_otp(
    body: OTPSendRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    code = "".join([str(random.randint(0, 9)) for _ in range(6)])
    expires_at = datetime.now(timezone.utc) + timedelta(minutes=10)
    vc = VerificationCode(email=body.email, code=code, expires_at=expires_at)
    db.add(vc)
    await db.flush()

    user_result = await db.execute(select(User).where(User.email == body.email))
    user = user_result.scalar_one_or_none()
    existing_ghost_id = None

    if user:
        ghost_result = await db.execute(
            select(AnonymousProfile).where(AnonymousProfile.user_id == user.id)
        )
        profile = ghost_result.scalar_one_or_none()
        if not profile:
            profile = AnonymousProfile(ghost_id=uuid.uuid4(), user_id=user.id)
            db.add(profile)
            await db.flush()
        existing_ghost_id = str(profile.ghost_id)
    else:
        ghost_id_header = request.headers.get("X-Ghost-ID")
        if ghost_id_header:
            existing_ghost_id = ghost_id_header
        else:
            new_ghost = AnonymousProfile(ghost_id=uuid.uuid4())
            db.add(new_ghost)
            await db.flush()
            existing_ghost_id = str(new_ghost.ghost_id)

    print(f"DEBUG: OTP for {body.email} is {code}, Ghost: {existing_ghost_id}")
    return OTPSendResponse(
        detail="Verification code sent.",
        debug_code=code,
        ghost_id=existing_ghost_id,
    )


@router.post("/identity/otp-verify/", response_model=OTPVerifyResponse)
async def verify_otp(
    body: OTPVerifyRequest,
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(VerificationCode).where(
            VerificationCode.email == body.email,
            VerificationCode.code == body.code,
        )
    )
    vc = result.scalar_one_or_none()
    if not vc or vc.is_used or datetime.now(timezone.utc) > vc.expires_at.replace(tzinfo=timezone.utc):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid or expired code.",
        )

    vc.is_used = True
    db.add(vc)

    user_result = await db.execute(select(User).where(User.email == body.email))
    user = user_result.scalar_one_or_none()
    if not user:
        user = User(email=body.email, username=body.email)
        db.add(user)
        await db.flush()

    ghost_result = await db.execute(
        select(AnonymousProfile).where(
            AnonymousProfile.ghost_id == body.ghost_id
        )
    )
    ghost = ghost_result.scalar_one_or_none()
    if not ghost:
        ghost = AnonymousProfile(ghost_id=body.ghost_id)
        db.add(ghost)
        await db.flush()

    has_anonymous_data = False
    board_result = await db.execute(
        select(Board).where(Board.creator_ghost_id == ghost.ghost_id).limit(1)
    )
    if board_result.scalar_one_or_none():
        has_anonymous_data = True
    else:
        note_result = await db.execute(
            select(Note).where(Note.creator_ghost_id == ghost.ghost_id).limit(1)
        )
        if note_result.scalar_one_or_none():
            has_anonymous_data = True

    conflict_exists = False
    user_ghost_result = await db.execute(
        select(AnonymousProfile).where(AnonymousProfile.user_id == user.id)
    )
    user_ghost = user_ghost_result.scalar_one_or_none()

    if user_ghost and user_ghost != ghost:
        if has_anonymous_data:
            conflict_exists = True
        else:
            ghost = user_ghost
    else:
        if has_anonymous_data and not ghost.user_id:
            conflict_exists = True

    if not conflict_exists:
        ghost.user_id = user.id
        db.add(ghost)

    await db.flush()

    access_token = create_access_token(user.id)
    refresh_token = create_refresh_token(user.id)

    anonymous_boards = []
    if conflict_exists:
        boards_result = await db.execute(
            select(Board).where(Board.creator_ghost_id == ghost.ghost_id)
        )
        for b in boards_result.scalars().all():
            anonymous_boards.append(
                AnonymousBoardSummary(
                    id=str(b.id),
                    title=b.title,
                    created_at=b.created_at.isoformat() if b.created_at else "",
                )
            )

    final_ghost_id = str(ghost.ghost_id)
    if user_ghost:
        final_ghost_id = str(user_ghost.ghost_id)

    return OTPVerifyResponse(
        detail="Identity verified.",
        user=UserData(
            id=str(user.id),
            email=user.email,
            username=user.username,
            created_at=user.created_at.isoformat() if user.created_at else "",
            ghost_id=final_ghost_id,
        ),
        has_conflict=conflict_exists,
        anonymous_boards=anonymous_boards,
        tokens=TokenPair(refresh=refresh_token, access=access_token),
    )


@router.post("/identity/logout/")
async def logout(body: LogoutRequest):
    token = decode_token(body.refresh)
    if not token:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid token."
        )
    return {"detail": "Successfully logged out."}


@router.get("/identity/profile/", response_model=UserProfileResponse)
async def get_profile(user: User = Depends(require_user)):
    ghost_id = None
    if user.ghost_profile:
        ghost_id = user.ghost_profile.ghost_id
    return UserProfileResponse(
        id=user.id,
        email=user.email,
        username=user.username,
        ghost_id=ghost_id,
        created_at=user.created_at,
    )


@router.patch("/identity/profile/", response_model=UserProfileResponse)
async def update_profile(
    body: UserProfileUpdate,
    user: User = Depends(require_user),
    db: AsyncSession = Depends(get_db),
):
    if body.username is not None:
        user.username = body.username
        db.add(user)
        await db.flush()
    ghost_id = None
    if user.ghost_profile:
        ghost_id = user.ghost_profile.ghost_id
    return UserProfileResponse(
        id=user.id,
        email=user.email,
        username=user.username,
        ghost_id=ghost_id,
        created_at=user.created_at,
    )


@router.post("/identity/refresh/")
async def refresh_token(body: dict):
    refresh = body.get("refresh")
    if not refresh:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="Refresh token required."
        )
    payload = decode_token(refresh)
    if not payload or payload.get("type") != "refresh":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid refresh token."
        )
    user_id = payload.get("sub")
    if not user_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid token payload."
        )
    new_access = create_access_token(uuid.UUID(user_id))
    return {"access": new_access}
