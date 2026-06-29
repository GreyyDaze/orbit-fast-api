import logging
from datetime import datetime, timedelta, timezone

from sqlalchemy import select, update

from app.database import async_session_factory
from app.models.identity import AnonymousProfile
from app.models.workspace import Board

logger = logging.getLogger(__name__)


async def _purge():
    now = datetime.now(timezone.utc)
    thirty_days_ago = now - timedelta(days=30)
    seven_days_ago = now - timedelta(days=7)

    logger.info("Starting purge check...")

    async with async_session_factory() as session:
        # Soft delete expired ghost profiles
        result = await session.execute(
            select(AnonymousProfile.ghost_id).where(
                AnonymousProfile.created_at < thirty_days_ago,
                AnonymousProfile.is_soft_deleted == False,
                AnonymousProfile.is_pro == False,
            )
        )
        profile_ids = result.scalars().all()
        if profile_ids:
            await session.execute(
                update(AnonymousProfile)
                .where(AnonymousProfile.ghost_id.in_(profile_ids))
                .values(is_soft_deleted=True, soft_deleted_at=now)
            )
            logger.warning(f"Soft-deleted {len(profile_ids)} expired Ghost Profiles.")

        # Hard delete expired soft-deleted profiles
        result = await session.execute(
            select(AnonymousProfile).where(
                AnonymousProfile.is_soft_deleted == True,
                AnonymousProfile.soft_deleted_at < seven_days_ago,
            )
        )
        hard_delete = result.scalars().all()
        if hard_delete:
            for profile in hard_delete:
                await session.delete(profile)
            logger.info(f"Permanently purged {len(hard_delete)} Ghost Profiles.")

        # Soft delete unclaimed boards
        result = await session.execute(
            select(Board.id).where(
                Board.created_at < thirty_days_ago,
                Board.is_soft_deleted == False,
                Board.creator_ghost.has(user_id=None),
                Board.creator_ghost.has(is_pro=False),
            )
        )
        board_ids = result.scalars().all()
        if board_ids:
            await session.execute(
                update(Board)
                .where(Board.id.in_(board_ids))
                .values(is_soft_deleted=True, soft_deleted_at=now)
            )
            logger.warning(f"Soft-deleted {len(board_ids)} unclaimed Boards.")

        # Hard delete expired soft-deleted boards
        result = await session.execute(
            select(Board).where(
                Board.is_soft_deleted == True,
                Board.soft_deleted_at < seven_days_ago,
            )
        )
        hard_delete_boards = result.scalars().all()
        if hard_delete_boards:
            for b in hard_delete_boards:
                await session.delete(b)
            logger.info(f"Permanently purged {len(hard_delete_boards)} unclaimed Boards.")

        await session.commit()

        if not any([profile_ids, hard_delete, board_ids, hard_delete_boards]):
            logger.info("No expired data found. System clean.")


def purge_data():
    import asyncio
    asyncio.run(_purge())
