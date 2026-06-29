import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy import (
    Integer,
    and_,
    delete,
    desc,
    func,
    or_,
    select,
)
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.dependencies import get_current_user, get_ghost, require_ghost, require_user
from app.models.identity import AnonymousProfile, User
from app.models.workspace import AccessRequest, Board, BoardInvite, Note, Upvote
from app.schemas.workspace import (
    AccessRequestAction,
    AccessRequestCreate,
    BoardCreate,
    BoardUpdate,
    InviteRequest,
    NoteCreate,
    NoteUpdate,
)
from app.websocket.manager import manager

router = APIRouter(tags=["workspace"])


async def _check_admin(
    board_id: uuid.UUID,
    request: Request,
    ghost: AnonymousProfile | None,
    user: User | None,
    db: AsyncSession,
) -> Board:
    result = await db.execute(
        select(Board).where(Board.id == board_id, Board.is_soft_deleted == False)
    )
    board = result.scalar_one_or_none()
    if not board:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Board not found.")

    admin_token = request.headers.get("X-Admin-Token")
    is_owner = ghost and board.creator_ghost_id == ghost.ghost_id
    is_token = admin_token and str(board.secret_admin_token) == admin_token
    is_user_owner = False
    if user:
        ghost_of_user = await db.execute(
            select(AnonymousProfile).where(AnonymousProfile.user_id == user.id)
        )
        user_ghost = ghost_of_user.scalar_one_or_none()
        is_user_owner = user_ghost and board.creator_ghost_id == user_ghost.ghost_id

    if not (is_owner or is_token or is_user_owner):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have permission to perform this action.",
        )
    return board


async def _serialize_note(note: Note, ghost: AnonymousProfile | None, db: AsyncSession) -> dict:
    upvote_count_result = await db.execute(
        select(func.count(Upvote.id)).where(Upvote.note_id == note.id)
    )
    upvote_count = upvote_count_result.scalar() or 0

    is_upvoted = False
    if ghost:
        upvoted_result = await db.execute(
            select(Upvote).where(
                Upvote.note_id == note.id, Upvote.ghost_id == ghost.ghost_id
            )
        )
        is_upvoted = upvoted_result.scalar_one_or_none() is not None

    is_author = ghost is not None and note.creator_ghost_id == ghost.ghost_id

    author_label = f"#{str(note.id)[:4]}"
    if not note.is_anonymous_to_public:
        board_result = await db.execute(select(Board).where(Board.id == note.board_id))
        board = board_result.scalar_one_or_none()
        if board and note.creator_ghost_id == board.creator_ghost_id:
            ghost_user_result = await db.execute(
                select(AnonymousProfile).where(
                    AnonymousProfile.ghost_id == board.creator_ghost_id,
                    AnonymousProfile.user_id.isnot(None),
                )
            )
            owner_ghost = ghost_user_result.scalar_one_or_none()
            if owner_ghost:
                user_result = await db.execute(select(User).where(User.id == owner_ghost.user_id))
                owner_user = user_result.scalar_one_or_none()
                if owner_user:
                    author_label = f"ADMIN ({owner_user.username})"
                else:
                    author_label = "ADMIN"
            else:
                author_label = "ADMIN"

    return {
        "id": str(note.id),
        "board": str(note.board_id),
        "content": note.content,
        "colour": note.colour,
        "position_x": note.position_x,
        "position_y": note.position_y,
        "upvotes": upvote_count,
        "creator_ghost": str(note.creator_ghost_id),
        "created_at": note.created_at.isoformat() if note.created_at else "",
        "is_author": is_author,
        "is_upvoted": is_upvoted,
        "is_anonymous_to_public": note.is_anonymous_to_public,
        "author_label": author_label,
    }


async def _serialize_board(
    board: Board,
    ghost: AnonymousProfile | None,
    user: User | None,
    db: AsyncSession,
    include_notes: bool = True,
) -> dict:
    is_admin = False
    if ghost and board.creator_ghost_id == ghost.ghost_id:
        is_admin = True
    if user:
        user_ghost = await db.execute(
            select(AnonymousProfile).where(AnonymousProfile.user_id == user.id)
        )
        ug = user_ghost.scalar_one_or_none()
        if ug and board.creator_ghost_id == ug.ghost_id:
            is_admin = True

    owner = None
    if board.creator_ghost_id:
        owner_ghost = await db.execute(
            select(AnonymousProfile).where(
                AnonymousProfile.ghost_id == board.creator_ghost_id,
                AnonymousProfile.user_id.isnot(None),
            )
        )
        og = owner_ghost.scalar_one_or_none()
        if og and og.user_id:
            owner_user = await db.execute(select(User).where(User.id == og.user_id))
            ou = owner_user.scalar_one_or_none()
            if ou:
                owner = {
                    "id": str(ou.id),
                    "email": ou.email,
                    "username": ou.username,
                    "ghost_id": str(og.ghost_id),
                    "created_at": ou.created_at.isoformat() if ou.created_at else "",
                }

    invites = []
    invites_result = await db.execute(
        select(BoardInvite).where(BoardInvite.board_id == board.id)
    )
    for inv in invites_result.scalars().all():
        invites.append({
            "id": inv.id,
            "email": inv.email,
            "invited_at": inv.invited_at.isoformat() if inv.invited_at else "",
        })

    note_count_result = await db.execute(
        select(func.count(Note.id)).where(Note.board_id == board.id)
    )
    note_count = note_count_result.scalar() or 0

    notes = []
    if include_notes:
        notes_result = await db.execute(
            select(Note).where(Note.board_id == board.id).order_by(desc(Note.created_at))
        )
        for n in notes_result.scalars().all():
            notes.append(await _serialize_note(n, ghost, db))

    return {
        "id": str(board.id),
        "title": board.title,
        "notes": notes,
        "owner": owner,
        "is_claimed": board.creator_ghost_id is not None,
        "is_public": board.is_public,
        "is_admin": is_admin,
        "created_at": board.created_at.isoformat() if board.created_at else "",
        "note_count": note_count,
        "invites": invites,
    }


# ---- Boards ----


@router.get("/workspace/boards/")
async def list_boards(
    request: Request,
    ghost: AnonymousProfile | None = Depends(get_ghost),
    user: User | None = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    limit: int = Query(20, ge=1, le=1000),
    offset: int = Query(0, ge=0),
):
    conditions = [Board.is_soft_deleted == False]
    public_condition = Board.is_public == True
    ghost_condition = Board.creator_ghost_id == ghost.ghost_id if ghost else None
    user_condition = None
    invite_condition = None
    if user:
        user_ghost = await db.execute(
            select(AnonymousProfile).where(AnonymousProfile.user_id == user.id)
        )
        ug = user_ghost.scalar_one_or_none()
        if ug:
            user_condition = Board.creator_ghost_id == ug.ghost_id
        invite_condition = Board.invites.any(BoardInvite.email == user.email)

    access_conditions = [public_condition]
    if ghost_condition is not None:
        access_conditions.append(ghost_condition)
    if user_condition is not None:
        access_conditions.append(user_condition)
    if invite_condition is not None:
        access_conditions.append(invite_condition)
    conditions.append(or_(*access_conditions))

    count_result = await db.execute(select(func.count(Board.id)).where(and_(*conditions)))
    total = count_result.scalar() or 0

    result = await db.execute(
        select(Board)
        .where(and_(*conditions))
        .order_by(desc(Board.created_at))
        .offset(offset)
        .limit(limit)
    )
    boards = result.scalars().all()

    items = [await _serialize_board(b, ghost, user, db, include_notes=False) for b in boards]
    return {
        "count": total,
        "next": f"?limit={limit}&offset={offset + limit}" if offset + limit < total else None,
        "previous": f"?limit={limit}&offset={max(0, offset - limit)}" if offset > 0 else None,
        "results": items,
    }


@router.get("/workspace/boards/discover/")
async def discover_boards(
    db: AsyncSession = Depends(get_db),
    sort: str = Query("recent"),
    search: str | None = Query(None),
    limit: int = Query(20, ge=1, le=1000),
    offset: int = Query(0, ge=0),
):
    conditions = [Board.is_public == True, Board.is_soft_deleted == False]
    if search:
        conditions.append(
            or_(Board.title.ilike(f"%{search}%"), Board.notes.any(Note.content.ilike(f"%{search}%")))
        )

    count_result = await db.execute(select(func.count(Board.id)).where(and_(*conditions)))
    total = count_result.scalar() or 0

    query = (
        select(
            Board,
            func.count(Note.id).label("note_count"),
            func.coalesce(func.sum(Upvote.id.cast(Integer)), 0).label("total_upvotes"),
        )
        .outerjoin(Note, Note.board_id == Board.id)
        .outerjoin(Upvote, Upvote.note_id == Note.id)
        .where(and_(*conditions))
        .group_by(Board.id)
    )
    query = query.order_by(desc("total_upvotes") if sort == "popular" else desc(Board.created_at))
    query = query.offset(offset).limit(limit)
    rows = (await db.execute(query)).all()

    items = []
    for row in rows:
        board = row[0]
        items.append({
            "id": str(board.id),
            "title": board.title,
            "created_at": board.created_at.isoformat() if board.created_at else "",
            "note_count": row[1] or 0,
            "total_upvotes": row[2] or 0,
        })
    return {
        "count": total,
        "next": f"?limit={limit}&offset={offset + limit}" if offset + limit < total else None,
        "previous": f"?limit={limit}&offset={max(0, offset - limit)}" if offset > 0 else None,
        "results": items,
    }


@router.get("/workspace/boards/my-boards/")
async def my_boards(
    user: User = Depends(require_user),
    db: AsyncSession = Depends(get_db),
    limit: int = Query(20, ge=1, le=1000),
    offset: int = Query(0, ge=0),
):
    user_ghost = await db.execute(
        select(AnonymousProfile).where(AnonymousProfile.user_id == user.id)
    )
    ug = user_ghost.scalar_one_or_none()
    if not ug:
        return {"count": 0, "next": None, "previous": None, "results": []}

    conditions = [Board.creator_ghost_id == ug.ghost_id, Board.is_soft_deleted == False]
    count = (await db.execute(select(func.count(Board.id)).where(and_(*conditions)))).scalar() or 0
    result = await db.execute(
        select(Board).where(and_(*conditions)).order_by(desc(Board.created_at)).offset(offset).limit(limit)
    )
    items = [await _serialize_board(b, ug, user, db, include_notes=False) for b in result.scalars().all()]
    return {"count": count, "next": None, "previous": None, "results": items}


@router.get("/workspace/boards/invited/")
async def invited_boards(
    user: User = Depends(require_user),
    db: AsyncSession = Depends(get_db),
    limit: int = Query(20, ge=1, le=1000),
    offset: int = Query(0, ge=0),
):
    conditions = [Board.is_soft_deleted == False, Board.invites.any(BoardInvite.email == user.email)]
    count = (await db.execute(select(func.count(Board.id)).where(and_(*conditions)))).scalar() or 0
    result = await db.execute(
        select(Board).where(and_(*conditions)).order_by(desc(Board.created_at)).offset(offset).limit(limit)
    )
    ug = (await db.execute(select(AnonymousProfile).where(AnonymousProfile.user_id == user.id))).scalar_one_or_none()
    items = [await _serialize_board(b, ug, user, db, include_notes=False) for b in result.scalars().all()]
    return {"count": count, "next": None, "previous": None, "results": items}


@router.get("/workspace/boards/history/")
async def board_history(
    ghost: AnonymousProfile = Depends(require_ghost),
    user: User | None = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    limit: int = Query(20, ge=1, le=1000),
    offset: int = Query(0, ge=0),
):
    conditions = [Board.creator_ghost_id == ghost.ghost_id, Board.is_soft_deleted == False]
    count = (await db.execute(select(func.count(Board.id)).where(and_(*conditions)))).scalar() or 0
    result = await db.execute(
        select(Board).where(and_(*conditions)).order_by(desc(Board.created_at)).offset(offset).limit(limit)
    )
    items = [await _serialize_board(b, ghost, user, db, include_notes=False) for b in result.scalars().all()]
    return {"count": count, "next": None, "previous": None, "results": items}


@router.get("/workspace/boards/{board_id}/")
async def get_board(
    board_id: uuid.UUID,
    request: Request,
    ghost: AnonymousProfile | None = Depends(get_ghost),
    user: User | None = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(Board).where(Board.id == board_id, Board.is_soft_deleted == False)
    )
    board = result.scalar_one_or_none()
    if not board:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail={"detail": "Board not found.", "code": "board_not_found"})

    if not board.is_public:
        is_owner = ghost and board.creator_ghost_id == ghost.ghost_id
        is_user_owner = False
        is_invited = False
        is_token = False
        if user:
            ug = (await db.execute(select(AnonymousProfile).where(AnonymousProfile.user_id == user.id))).scalar_one_or_none()
            if ug and board.creator_ghost_id == ug.ghost_id:
                is_user_owner = True
            is_invited = (await db.execute(select(BoardInvite).where(BoardInvite.board_id == board.id, BoardInvite.email == user.email))).scalar_one_or_none() is not None
        admin_token = request.headers.get("X-Admin-Token")
        is_token = admin_token and str(board.secret_admin_token) == admin_token
        if not (is_owner or is_user_owner or is_invited or is_token):
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail={"detail": "This board is private.", "code": "private_board"})

    return await _serialize_board(board, ghost, user, db, include_notes=True)


@router.post("/workspace/boards/", response_model=dict, status_code=status.HTTP_201_CREATED)
async def create_board(
    body: BoardCreate,
    ghost: AnonymousProfile = Depends(require_ghost),
    db: AsyncSession = Depends(get_db),
):
    if not ghost.is_pro:
        cnt = (await db.execute(select(func.count(Board.id)).where(Board.creator_ghost_id == ghost.ghost_id, Board.is_soft_deleted == False))).scalar() or 0
        if cnt >= 2:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail={"detail": "Free tier limit reached. You can only create up to 2 active boards.", "code": "limit_reached"},
            )

    board = Board(title=body.title, is_public=body.is_public, creator_ghost_id=ghost.ghost_id)
    db.add(board)
    await db.flush()
    serialized = await _serialize_board(board, ghost, None, db, include_notes=False)
    return {"board": serialized, "secret_admin_token": str(board.secret_admin_token)}


@router.patch("/workspace/boards/{board_id}/")
async def update_board(
    board_id: uuid.UUID,
    body: BoardUpdate,
    request: Request,
    ghost: AnonymousProfile | None = Depends(get_ghost),
    user: User | None = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    board = await _check_admin(board_id, request, ghost, user, db)
    for key, value in body.model_dump(exclude_unset=True).items():
        setattr(board, key, value)
    db.add(board)
    await db.flush()
    await manager.broadcast(str(board.id), "BOARD_UPDATED", {"id": str(board.id)})
    return await _serialize_board(board, ghost, user, db, include_notes=False)


@router.delete("/workspace/boards/{board_id}/", status_code=status.HTTP_204_NO_CONTENT)
async def delete_board(
    board_id: uuid.UUID,
    request: Request,
    ghost: AnonymousProfile | None = Depends(get_ghost),
    user: User | None = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    board = await _check_admin(board_id, request, ghost, user, db)
    board.is_soft_deleted = True
    board.soft_deleted_at = datetime.now(timezone.utc)
    db.add(board)
    await db.flush()
    await manager.broadcast(str(board.id), "BOARD_DELETED", {"id": str(board.id)})


@router.post("/workspace/boards/{board_id}/claim/")
async def claim_board(
    board_id: uuid.UUID,
    request: Request,
    user: User = Depends(require_user),
    ghost: AnonymousProfile | None = Depends(get_ghost),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(select(Board).where(Board.id == board_id, Board.is_soft_deleted == False))
    board = result.scalar_one_or_none()
    if not board:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Board not found.")

    admin_token = request.headers.get("X-Admin-Token")
    is_token_match = admin_token and str(board.secret_admin_token) == admin_token
    is_ghost_owner = ghost and board.creator_ghost_id == ghost.ghost_id
    if not is_ghost_owner and not is_token_match:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="You can only claim boards you created or have the master key for.")

    user_ghost = (await db.execute(select(AnonymousProfile).where(AnonymousProfile.user_id == user.id))).scalar_one_or_none()

    if board.creator_ghost_id:
        creator_ghost = (await db.execute(select(AnonymousProfile).where(AnonymousProfile.ghost_id == board.creator_ghost_id))).scalar_one_or_none()
        if creator_ghost and creator_ghost.user_id:
            if creator_ghost.user_id == user.id:
                return {"detail": "You already own this board.", "board": await _serialize_board(board, ghost, user, db)}
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Board is already claimed by another user.")

    target_ghost = ghost
    if not ghost or not ghost.user_id:
        target_ghost = user_ghost or AnonymousProfile(ghost_id=uuid.uuid4(), user_id=user.id)
        if target_ghost is not ghost:
            db.add(target_ghost)
    elif ghost.user_id != user.id:
        if is_token_match:
            target_ghost = user_ghost or AnonymousProfile(ghost_id=uuid.uuid4(), user_id=user.id)
            if target_ghost is not ghost:
                db.add(target_ghost)
        else:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Identity conflict. This identity belongs to another user.")

    if board.creator_ghost_id != target_ghost.ghost_id:
        board.creator_ghost_id = target_ghost.ghost_id
        db.add(board)
    await db.flush()
    return {"detail": "Board claimed successfully.", "board": await _serialize_board(board, target_ghost, user, db)}


@router.post("/workspace/boards/{board_id}/revoke-link/")
async def revoke_link(
    board_id: uuid.UUID,
    request: Request,
    ghost: AnonymousProfile | None = Depends(get_ghost),
    user: User | None = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    board = await _check_admin(board_id, request, ghost, user, db)
    board.secret_admin_token = uuid.uuid4()
    db.add(board)
    await db.flush()
    return {"detail": "Admin link revoked and regenerated.", "new_admin_token": str(board.secret_admin_token)}


@router.get("/workspace/boards/{board_id}/access-requests/")
async def list_access_requests(
    board_id: uuid.UUID,
    request: Request,
    ghost: AnonymousProfile | None = Depends(get_ghost),
    user: User | None = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    await _check_admin(board_id, request, ghost, user, db)
    result = await db.execute(
        select(AccessRequest).where(AccessRequest.board_id == board_id, AccessRequest.status == "PENDING").order_by(desc(AccessRequest.created_at))
    )
    return [
        {"id": r.id, "board": str(r.board_id), "ghost_id": str(r.ghost_id), "email": r.email, "message": r.message, "status": r.status, "created_at": r.created_at.isoformat() if r.created_at else ""}
        for r in result.scalars().all()
    ]


@router.patch("/workspace/boards/{board_id}/access-requests/")
async def handle_access_request(
    board_id: uuid.UUID,
    body: AccessRequestAction,
    request: Request,
    ghost: AnonymousProfile | None = Depends(get_ghost),
    user: User | None = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    await _check_admin(board_id, request, ghost, user, db)
    req = (await db.execute(select(AccessRequest).where(AccessRequest.id == body.request_id, AccessRequest.board_id == board_id))).scalar_one_or_none()
    if not req:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Request not found.")
    req.status = body.status
    db.add(req)
    if body.status == "APPROVED" and req.email:
        if not (await db.execute(select(BoardInvite).where(BoardInvite.board_id == board_id, BoardInvite.email == req.email))).scalar_one_or_none():
            db.add(BoardInvite(board_id=board_id, email=req.email))
    await db.flush()
    if body.status == "REJECTED":
        await manager.broadcast(str(board_id), "ACCESS_REJECTED", {"email": req.email, "ghost_id": str(req.ghost_id)})
    return {"detail": f"Request {body.status.lower()}."}


@router.post("/workspace/boards/{board_id}/request-access/")
async def request_access(
    board_id: uuid.UUID,
    body: AccessRequestCreate,
    ghost: AnonymousProfile = Depends(require_ghost),
    db: AsyncSession = Depends(get_db),
):
    board = (await db.execute(select(Board).where(Board.id == board_id, Board.is_soft_deleted == False))).scalar_one_or_none()
    if not board:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Board not found.")

    existing = (await db.execute(select(AccessRequest).where(AccessRequest.board_id == board_id, AccessRequest.ghost_id == ghost.ghost_id))).scalar_one_or_none()
    if existing:
        if existing.status == "REJECTED":
            existing.status = "PENDING"
            existing.message = body.message
            existing.email = body.email
            db.add(existing)
            await db.flush()
            return {"detail": "Request resubmitted."}
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Access request already submitted.")

    db.add(AccessRequest(board_id=board_id, ghost_id=ghost.ghost_id, email=body.email, message=body.message))
    await db.flush()
    return {"detail": "Request submitted."}


@router.post("/workspace/boards/{board_id}/invite/", status_code=status.HTTP_201_CREATED)
async def add_invite(
    board_id: uuid.UUID,
    body: InviteRequest,
    request: Request,
    ghost: AnonymousProfile | None = Depends(get_ghost),
    user: User | None = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    await _check_admin(board_id, request, ghost, user, db)
    if not (await db.execute(select(BoardInvite).where(BoardInvite.board_id == board_id, BoardInvite.email == body.email))).scalar_one_or_none():
        inv = BoardInvite(board_id=board_id, email=body.email)
        db.add(inv)
        await db.flush()
        await manager.broadcast(str(board_id), "ACCESS_GRANTED", {"email": body.email})
        return {"id": inv.id, "email": inv.email, "invited_at": inv.invited_at.isoformat() if inv.invited_at else ""}
    return {"detail": "Invite already exists."}


@router.delete("/workspace/boards/{board_id}/invite/", status_code=status.HTTP_204_NO_CONTENT)
async def remove_invite(
    board_id: uuid.UUID,
    body: InviteRequest,
    request: Request,
    ghost: AnonymousProfile | None = Depends(get_ghost),
    user: User | None = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    await _check_admin(board_id, request, ghost, user, db)
    await db.execute(delete(BoardInvite).where(BoardInvite.board_id == board_id, BoardInvite.email == body.email))
    await db.flush()


@router.get("/workspace/boards/check_permissions/")
async def check_permissions(
    board: uuid.UUID = Query(...),
    request: Request = None,
    ghost: AnonymousProfile | None = Depends(get_ghost),
    user: User | None = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    board_obj = (await db.execute(select(Board).where(Board.id == board, Board.is_soft_deleted == False))).scalar_one_or_none()
    if not board_obj:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Board not found.")

    admin_token = request.headers.get("X-Admin-Token")
    is_token_match = admin_token and str(board_obj.secret_admin_token) == admin_token
    is_owner = False
    if user:
        ug = (await db.execute(select(AnonymousProfile).where(AnonymousProfile.user_id == user.id))).scalar_one_or_none()
        if ug and board_obj.creator_ghost_id == ug.ghost_id:
            is_owner = True
    if ghost and board_obj.creator_ghost_id == ghost.ghost_id:
        is_owner = True
    return {"is_admin": is_owner or is_token_match, "is_owner": is_owner}


# ---- Notes ----


@router.get("/workspace/notes/")
async def list_notes(
    request: Request,
    board: uuid.UUID | None = Query(None),
    ghost: AnonymousProfile | None = Depends(get_ghost),
    user: User | None = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    search: str | None = Query(None),
    paginate: bool = Query(True),
    limit: int = Query(20, ge=1, le=1000),
    offset: int = Query(0, ge=0),
):
    conditions = [Note.board.has(Board.is_soft_deleted == False)]
    access_filter = [Note.board.has(Board.is_public == True)]
    if ghost:
        access_filter.append(Note.creator_ghost_id == ghost.ghost_id)
    if user:
        ug = (await db.execute(select(AnonymousProfile).where(AnonymousProfile.user_id == user.id))).scalar_one_or_none()
        if ug:
            access_filter.append(Note.board.has(Board.creator_ghost_id == ug.ghost_id))
        access_filter.append(Note.board.has(Board.invites.any(BoardInvite.email == user.email)))
    admin_token = request.headers.get("X-Admin-Token")
    if admin_token:
        access_filter.append(Note.board.has(Board.secret_admin_token == admin_token))

    conditions.append(or_(*access_filter))
    if board:
        conditions.append(Note.board_id == board)
    if search:
        conditions.append(Note.content.ilike(f"%{search}%"))

    if paginate:
        total = (await db.execute(select(func.count(Note.id)).where(and_(*conditions)))).scalar() or 0
        result = await db.execute(
            select(Note).where(and_(*conditions)).order_by(desc(Note.created_at)).offset(offset).limit(limit)
        )
        items = [await _serialize_note(n, ghost, db) for n in result.scalars().all()]
        return {"count": total, "next": None, "previous": None, "results": items}
    else:
        result = await db.execute(
            select(Note).where(and_(*conditions)).order_by(desc(Note.created_at))
        )
        return [await _serialize_note(n, ghost, db) for n in result.scalars().all()]


@router.post("/workspace/notes/", status_code=status.HTTP_201_CREATED)
async def create_note(
    body: NoteCreate,
    request: Request,
    ghost: AnonymousProfile = Depends(require_ghost),
    user: User | None = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    board_obj = (await db.execute(select(Board).where(Board.id == body.board, Board.is_soft_deleted == False))).scalar_one_or_none()
    if not board_obj:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Board not found.")

    admin_token = request.headers.get("X-Admin-Token")
    is_admin = board_obj.creator_ghost_id == ghost.ghost_id
    is_token = admin_token and str(board_obj.secret_admin_token) == admin_token
    is_invited = False
    if user:
        ug = (await db.execute(select(AnonymousProfile).where(AnonymousProfile.user_id == user.id))).scalar_one_or_none()
        if ug and board_obj.creator_ghost_id == ug.ghost_id:
            is_admin = True
        is_invited = (await db.execute(select(BoardInvite).where(BoardInvite.board_id == board_obj.id, BoardInvite.email == user.email))).scalar_one_or_none() is not None

    if not (board_obj.is_public or is_admin or is_invited or is_token):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="This board is private.")

    note = Note(
        board_id=body.board, creator_ghost_id=ghost.ghost_id, content=body.content,
        colour=body.colour, position_x=body.position_x, position_y=body.position_y,
        is_anonymous_to_public=body.is_anonymous_to_public,
    )
    db.add(note)
    await db.flush()
    serialized = await _serialize_note(note, ghost, db)
    await manager.broadcast(str(board_obj.id), "NOTE_CREATED", serialized)
    return serialized


@router.patch("/workspace/notes/{note_id}/")
async def update_note(
    note_id: uuid.UUID,
    body: NoteUpdate,
    request: Request,
    ghost: AnonymousProfile | None = Depends(get_ghost),
    user: User | None = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    note = (await db.execute(select(Note).where(Note.id == note_id))).scalar_one_or_none()
    if not note:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Note not found.")

    admin_token = request.headers.get("X-Admin-Token")
    board_obj = (await db.execute(select(Board).where(Board.id == note.board_id))).scalar_one_or_none()

    is_author = ghost and note.creator_ghost_id == ghost.ghost_id
    is_user_author = False
    if user:
        ug = (await db.execute(select(AnonymousProfile).where(AnonymousProfile.user_id == user.id))).scalar_one_or_none()
        if ug and note.creator_ghost_id == ug.ghost_id:
            is_user_author = True

    is_admin = False
    if board_obj:
        if ghost and board_obj.creator_ghost_id == ghost.ghost_id:
            is_admin = True
        if user:
            ug = (await db.execute(select(AnonymousProfile).where(AnonymousProfile.user_id == user.id))).scalar_one_or_none()
            if ug and board_obj.creator_ghost_id == ug.ghost_id:
                is_admin = True
        if admin_token and str(board_obj.secret_admin_token) == admin_token:
            is_admin = True

    if not (is_author or is_user_author):
        if is_admin:
            update_data = body.model_dump(exclude_unset=True)
            if set(update_data.keys()) - {"position_x", "position_y"}:
                raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Admins can only update position fields.")
        else:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="You do not have permission to update this note.")

    for key, value in body.model_dump(exclude_unset=True).items():
        setattr(note, key, value)
    db.add(note)
    await db.flush()
    serialized = await _serialize_note(note, ghost, db)
    if board_obj:
        await manager.broadcast(str(board_obj.id), "NOTE_UPDATED", serialized)
    return serialized


@router.delete("/workspace/notes/{note_id}/", status_code=status.HTTP_204_NO_CONTENT)
async def delete_note(
    note_id: uuid.UUID,
    request: Request,
    ghost: AnonymousProfile | None = Depends(get_ghost),
    user: User | None = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    note = (await db.execute(select(Note).where(Note.id == note_id))).scalar_one_or_none()
    if not note:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Note not found.")

    is_author = ghost and note.creator_ghost_id == ghost.ghost_id
    is_user_author = False
    if user:
        ug = (await db.execute(select(AnonymousProfile).where(AnonymousProfile.user_id == user.id))).scalar_one_or_none()
        if ug and note.creator_ghost_id == ug.ghost_id:
            is_user_author = True
    if not (is_author or is_user_author):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="You do not have permission to delete this note.")

    board_id = note.board_id
    await db.delete(note)
    await db.flush()
    await manager.broadcast(str(board_id), "NOTE_DELETED", {"id": str(note_id)})


@router.post("/workspace/notes/{note_id}/toggle_upvote/")
async def toggle_upvote(
    note_id: uuid.UUID,
    ghost: AnonymousProfile = Depends(require_ghost),
    db: AsyncSession = Depends(get_db),
):
    note = (await db.execute(select(Note).where(Note.id == note_id))).scalar_one_or_none()
    if not note:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Note not found.")
    if note.creator_ghost_id == ghost.ghost_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Cannot upvote own note.")

    upvote = (await db.execute(select(Upvote).where(Upvote.note_id == note_id, Upvote.ghost_id == ghost.ghost_id))).scalar_one_or_none()
    if upvote:
        await db.delete(upvote)
        await db.flush()
        note = (await db.execute(select(Note).where(Note.id == note_id))).scalar_one_or_none()
        count = (await db.execute(select(func.count(Upvote.id)).where(Upvote.note_id == note_id))).scalar() or 0
        await manager.broadcast(str(note.board_id), "NOTE_UPDATED", await _serialize_note(note, ghost, db))
        return {"upvotes": count, "action": "unvoted"}
    else:
        db.add(Upvote(note_id=note_id, ghost_id=ghost.ghost_id))
        note.position_x = float(note.position_x) * 0.95
        note.position_y = float(note.position_y) * 0.95
        db.add(note)
        await db.flush()
        count = (await db.execute(select(func.count(Upvote.id)).where(Upvote.note_id == note_id))).scalar() or 0
        await manager.broadcast(str(note.board_id), "NOTE_UPDATED", await _serialize_note(note, ghost, db))
        return {"upvotes": count, "action": "upvoted"}


@router.get("/workspace/notes/created-by-me/")
async def notes_created_by_me(
    ghost: AnonymousProfile | None = Depends(get_ghost),
    user: User | None = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    search: str | None = Query(None),
    board: uuid.UUID | None = Query(None),
    paginate: bool = Query(True),
    limit: int = Query(20, ge=1, le=1000),
    offset: int = Query(0, ge=0),
):
    ghost_ids = []
    if ghost:
        ghost_ids.append(ghost.ghost_id)
    if user and user.ghost_profile:
        ghost_ids.append(user.ghost_profile.ghost_id)
    if not ghost_ids:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="No identity found.")

    conditions = [Note.creator_ghost_id.in_(ghost_ids), Note.board.has(Board.is_soft_deleted == False)]
    if search:
        conditions.append(Note.content.ilike(f"%{search}%"))
    if board:
        conditions.append(Note.board_id == board)

    if paginate:
        total = (await db.execute(select(func.count(Note.id)).where(and_(*conditions)))).scalar() or 0
        result = await db.execute(select(Note).where(and_(*conditions)).order_by(desc(Note.created_at)).offset(offset).limit(limit))
        items = [await _serialize_note(n, ghost, db) for n in result.scalars().all()]
        return {"count": total, "next": None, "previous": None, "results": items}
    else:
        result = await db.execute(select(Note).where(and_(*conditions)).order_by(desc(Note.created_at)))
        return [await _serialize_note(n, ghost, db) for n in result.scalars().all()]


@router.get("/workspace/notes/upvoted-by-me/")
async def notes_upvoted_by_me(
    ghost: AnonymousProfile | None = Depends(get_ghost),
    user: User | None = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    search: str | None = Query(None),
    board: uuid.UUID | None = Query(None),
    paginate: bool = Query(True),
    limit: int = Query(20, ge=1, le=1000),
    offset: int = Query(0, ge=0),
):
    ghost_ids = []
    if ghost:
        ghost_ids.append(ghost.ghost_id)
    if user and user.ghost_profile:
        ghost_ids.append(user.ghost_profile.ghost_id)
    if not ghost_ids:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="No identity found.")

    conditions = [Note.upvotes.any(Upvote.ghost_id.in_(ghost_ids)), Note.board.has(Board.is_soft_deleted == False)]
    if search:
        conditions.append(Note.content.ilike(f"%{search}%"))
    if board:
        conditions.append(Note.board_id == board)

    if paginate:
        total = (await db.execute(select(func.count(Note.id)).where(and_(*conditions)))).scalar() or 0
        result = await db.execute(select(Note).where(and_(*conditions)).order_by(desc(Note.created_at)).distinct().offset(offset).limit(limit))
        items = [await _serialize_note(n, ghost, db) for n in result.scalars().all()]
        return {"count": total, "next": None, "previous": None, "results": items}
    else:
        result = await db.execute(select(Note).where(and_(*conditions)).order_by(desc(Note.created_at)).distinct())
        return [await _serialize_note(n, ghost, db) for n in result.scalars().all()]
