import uuid  # Generates unique session-family IDs.
from datetime import datetime  # Imports the datetime type.
from sqlalchemy import String, DateTime, ForeignKey  # Imports database column types.
from sqlalchemy.orm import Mapped, mapped_column  # Imports SQLAlchemy ORM mapping tools.
from app.database.base import Base  # Imports the shared SQLAlchemy Base class.


class TokenFamily(Base):  # Defines the login-session database model.
    __tablename__ = "token_families"  # Sets the PostgreSQL table name.

    family_id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))  # Stores the unique session ID.
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False, index=True)  # Links the session to its user.
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)  # Stores when the session was created.
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)  # Stores the maximum 30-day session expiry.
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)  # Stores when the session was revoked.