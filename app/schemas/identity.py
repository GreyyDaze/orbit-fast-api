import uuid
from datetime import datetime

from pydantic import BaseModel, EmailStr


class GhostGenerateResponse(BaseModel):
    ghost_id: str
    detail: str


class OTPSendRequest(BaseModel):
    email: EmailStr


class OTPSendResponse(BaseModel):
    detail: str
    debug_code: str
    ghost_id: str


class OTPVerifyRequest(BaseModel):
    email: EmailStr
    code: str
    ghost_id: uuid.UUID


class UserData(BaseModel):
    id: str
    email: str
    username: str
    created_at: str
    ghost_id: str


class TokenPair(BaseModel):
    refresh: str
    access: str


class AnonymousBoardSummary(BaseModel):
    id: str
    title: str
    created_at: str


class OTPVerifyResponse(BaseModel):
    detail: str
    user: UserData
    has_conflict: bool
    anonymous_boards: list[AnonymousBoardSummary]
    tokens: TokenPair


class LogoutRequest(BaseModel):
    refresh: str


class MigrateGhostDataRequest(BaseModel):
    source_ghost_id: uuid.UUID


class UserProfileResponse(BaseModel):
    id: uuid.UUID
    email: str
    username: str
    ghost_id: uuid.UUID | None
    created_at: datetime

    model_config = {"from_attributes": True}


class UserProfileUpdate(BaseModel):
    username: str | None = None


class GhostProfileResponse(BaseModel):
    ghost_id: str
    is_pro: bool
    created_at: str
    board_count: int
    board_limit: int | None
    is_soft_deleted: bool
    has_account: bool
