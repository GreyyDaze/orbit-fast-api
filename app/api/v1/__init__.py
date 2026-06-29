from fastapi import APIRouter

from app.api.v1 import identity, payments, workspace

router = APIRouter(prefix="/api/v1")
router.include_router(identity.router)
router.include_router(workspace.router)
router.include_router(payments.router)
