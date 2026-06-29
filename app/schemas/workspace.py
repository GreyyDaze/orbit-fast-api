import uuid
from datetime import datetime

from pydantic import BaseModel


class NoteCreate(BaseModel):
    board: uuid.UUID
    content: str = ""
    colour: str = "YELLOW"
    position_x: float = 0
    position_y: float = 0
    is_anonymous_to_public: bool = True


class NoteUpdate(BaseModel):
    content: str | None = None
    colour: str | None = None
    position_x: float | None = None
    position_y: float | None = None
    is_anonymous_to_public: bool | None = None


class NoteResponse(BaseModel):
    id: uuid.UUID
    board: uuid.UUID
    content: str
    colour: str
    position_x: float
    position_y: float
    upvotes: int = 0
    creator_ghost: uuid.UUID
    created_at: datetime
    is_author: bool = False
    is_upvoted: bool = False
    is_anonymous_to_public: bool = True
    author_label: str = ""

    model_config = {"from_attributes": True}


class BoardCreate(BaseModel):
    title: str = "Untitled Board"
    is_public: bool = True


class BoardUpdate(BaseModel):
    title: str | None = None
    is_public: bool | None = None


class BoardResponse(BaseModel):
    id: uuid.UUID
    title: str
    notes: list[NoteResponse] = []
    owner: dict | None = None
    is_claimed: bool = False
    is_public: bool = True
    is_admin: bool = False
    created_at: datetime
    note_count: int = 0
    invites: list[dict] = []

    model_config = {"from_attributes": True}


class BoardCreateResponse(BaseModel):
    board: BoardResponse
    secret_admin_token: str


class BoardDiscoveryResponse(BaseModel):
    id: uuid.UUID
    title: str
    created_at: datetime
    note_count: int = 0
    total_upvotes: int = 0

    model_config = {"from_attributes": True}


class AccessRequestCreate(BaseModel):
    email: str | None = None
    message: str = ""


class AccessRequestResponse(BaseModel):
    id: int
    board: uuid.UUID
    ghost_id: uuid.UUID
    email: str | None
    message: str
    status: str
    created_at: datetime

    model_config = {"from_attributes": True}


class AccessRequestAction(BaseModel):
    request_id: int
    status: str


class InviteRequest(BaseModel):
    email: str


class ToggleUpvoteResponse(BaseModel):
    upvotes: int
    action: str


class BoardClaimResponse(BaseModel):
    detail: str
    board: BoardResponse


class RevokeLinkResponse(BaseModel):
    detail: str
    new_admin_token: str


class PaginatedResponse(BaseModel):
    count: int
    next: str | None
    previous: str | None
    results: list
