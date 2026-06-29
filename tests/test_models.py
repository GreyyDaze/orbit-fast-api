import uuid
import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine, async_sessionmaker
from sqlalchemy.orm import sessionmaker
from app.database import Base
from app.models.identity import AnonymousProfile, User


@pytest_asyncio.fixture
async def db_session():
    engine = create_async_engine("sqlite+aiosqlite://", echo=True)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    async_session = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    async with async_session() as session:
        yield session
    await engine.dispose()


@pytest.mark.asyncio
async def test_anonymous_profile_creation(db_session: AsyncSession):
    profile = AnonymousProfile()
    db_session.add(profile)
    await db_session.commit()

    assert isinstance(profile.ghost_id, uuid.UUID)
    assert profile.is_pro is False
    assert profile.is_soft_deleted is False


@pytest.mark.asyncio
async def test_anonymous_profile_pro_upgrade(db_session: AsyncSession):
    profile = AnonymousProfile()
    db_session.add(profile)
    await db_session.commit()

    profile.is_pro = True
    profile.stripe_customer_id = "cus_test_123"
    db_session.add(profile)
    await db_session.commit()

    assert profile.is_pro is True
    assert profile.stripe_customer_id == "cus_test_123"


@pytest.mark.asyncio
async def test_link_profile_to_user(db_session: AsyncSession):
    user = User(email="test@example.com", username="test@example.com")
    db_session.add(user)
    await db_session.commit()

    profile = AnonymousProfile(user_id=user.id)
    db_session.add(profile)
    await db_session.commit()

    assert profile.user_id == user.id
