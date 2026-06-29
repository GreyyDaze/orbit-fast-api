import uuid
import pytest
import pytest_asyncio
from httpx import AsyncClient, ASGITransport
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine, async_sessionmaker
from app.database import Base, get_db
from app.models.identity import AnonymousProfile
from app.models.workspace import Board
from app.main import app


@pytest_asyncio.fixture
async def db_session():
    engine = create_async_engine("sqlite+aiosqlite://", echo=True)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    async_session = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    async with async_session() as session:
        yield session
    await engine.dispose()


@pytest_asyncio.fixture
async def client(db_session: AsyncSession):
    async def override_get_db():
        yield db_session
    app.dependency_overrides[get_db] = override_get_db
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac
    app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_create_board_limit_free_user(client: AsyncClient, db_session: AsyncSession):
    ghost = AnonymousProfile()
    db_session.add(ghost)
    await db_session.commit()
    ghost_id = str(ghost.ghost_id)

    for i in range(2):
        resp = await client.post(
            "/api/v1/workspace/boards/",
            json={"title": f"Board {i+1}"},
            headers={"X-Ghost-ID": ghost_id},
        )
        assert resp.status_code == 201

    resp = await client.post(
        "/api/v1/workspace/boards/",
        json={"title": "Board 3"},
        headers={"X-Ghost-ID": ghost_id},
    )
    assert resp.status_code == 400
    data = resp.json()
    assert data.get("code") == "limit_reached"
    assert data.get("detail") == "Free tier limit reached. You can only create up to 2 active boards."


@pytest.mark.asyncio
async def test_create_board_unlimited_pro_user(client: AsyncClient, db_session: AsyncSession):
    ghost = AnonymousProfile(is_pro=True)
    db_session.add(ghost)
    await db_session.commit()
    ghost_id = str(ghost.ghost_id)

    for i in range(3):
        resp = await client.post(
            "/api/v1/workspace/boards/",
            json={"title": f"Board {i+1}"},
            headers={"X-Ghost-ID": ghost_id},
        )
        assert resp.status_code == 201
