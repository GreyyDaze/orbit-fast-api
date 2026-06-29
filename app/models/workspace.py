import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


class Board(Base):
    __tablename__ = "boards"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    title: Mapped[str] = mapped_column(String(255), default="Untitled Board")
    creator_ghost_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("anonymous_profiles.ghost_id"), nullable=False
    )
    is_public: Mapped[bool] = mapped_column(Boolean, default=True)
    secret_admin_token: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), default=uuid.uuid4
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    is_soft_deleted: Mapped[bool] = mapped_column(Boolean, default=False)
    soft_deleted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    creator_ghost: Mapped["AnonymousProfile"] = relationship(
        "AnonymousProfile", back_populates="boards"
    )
    notes: Mapped[list["Note"]] = relationship(
        "Note", back_populates="board", cascade="all, delete-orphan"
    )
    invites: Mapped[list["BoardInvite"]] = relationship(
        "BoardInvite", back_populates="board", cascade="all, delete-orphan"
    )
    access_requests: Mapped[list["AccessRequest"]] = relationship(
        "AccessRequest", back_populates="board", cascade="all, delete-orphan"
    )


class Note(Base):
    __tablename__ = "notes"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    board_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("boards.id"), nullable=False
    )
    creator_ghost_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("anonymous_profiles.ghost_id"), nullable=False
    )
    content: Mapped[str] = mapped_column(Text, default="")
    colour: Mapped[str] = mapped_column(
        String(20),
        default="YELLOW",
    )
    position_x: Mapped[float] = mapped_column(Float, default=0)
    position_y: Mapped[float] = mapped_column(Float, default=0)
    is_anonymous_to_public: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

    board: Mapped["Board"] = relationship("Board", back_populates="notes")
    creator_ghost: Mapped["AnonymousProfile"] = relationship(
        "AnonymousProfile", back_populates="notes"
    )
    upvotes: Mapped[list["Upvote"]] = relationship(
        "Upvote", back_populates="note", cascade="all, delete-orphan"
    )


class Upvote(Base):
    __tablename__ = "upvotes"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    note_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("notes.id"), nullable=False
    )
    ghost_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("anonymous_profiles.ghost_id"), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

    __table_args__ = (
        UniqueConstraint("note_id", "ghost_id", name="uq_note_ghost_upvote"),
    )

    note: Mapped["Note"] = relationship("Note", back_populates="upvotes")
    ghost: Mapped["AnonymousProfile"] = relationship(
        "AnonymousProfile", back_populates="upvotes_cast"
    )


class BoardInvite(Base):
    __tablename__ = "board_invites"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    board_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("boards.id"), nullable=False
    )
    email: Mapped[str] = mapped_column(String(255), nullable=False)
    invited_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

    __table_args__ = (
        UniqueConstraint("board_id", "email", name="uq_board_email_invite"),
    )

    board: Mapped["Board"] = relationship("Board", back_populates="invites")


class AccessRequest(Base):
    __tablename__ = "access_requests"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    board_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("boards.id"), nullable=False
    )
    ghost_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("anonymous_profiles.ghost_id"), nullable=False
    )
    email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    message: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(20), default="PENDING")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

    __table_args__ = (
        UniqueConstraint("board_id", "ghost_id", name="uq_board_ghost_request"),
    )

    board: Mapped["Board"] = relationship("Board", back_populates="access_requests")
    ghost: Mapped["AnonymousProfile"] = relationship("AnonymousProfile")
