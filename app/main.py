import logging

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from contextlib import asynccontextmanager

from app.config import get_settings
from app.database import engine, Base

settings = get_settings()

logging.basicConfig(
    level=logging.INFO if settings.debug else logging.WARNING,
    format="%(asctime)s %(levelname)s %(message)s",
)


@asynccontextmanager
async def lifespan(app: FastAPI):
    try:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
    except Exception as e:
        logging.warning("Database not available at startup: %s", e)
    yield
    await engine.dispose()


app = FastAPI(
    title="Orbit Server",
    description="Anonymous feedback board backend API",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_allowed_origins_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*", "x-admin-token", "x-ghost-id"],
)

@app.exception_handler(HTTPException)
async def http_exception_handler(request, exc: HTTPException):
    headers = getattr(exc, "headers", None)
    detail = exc.detail
    if isinstance(detail, dict):
        return JSONResponse(status_code=exc.status_code, content=detail, headers=headers)
    return JSONResponse(status_code=exc.status_code, content={"detail": detail}, headers=headers)


from app.api.v1 import router as v1_router
app.include_router(v1_router)

from app.api.v1.ws import router as ws_router
app.include_router(ws_router, prefix="")


@app.get("/health")
async def health():
    return {"status": "ok"}
