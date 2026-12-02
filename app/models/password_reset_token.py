from datetime import datetime  # Provides the datetime type for expiry and usage timestamps.

from sqlalchemy import DateTime, ForeignKey, String, func  # Imports the required PostgreSQL column types and database functions.
from sqlalchemy.orm import Mapped, mapped_column  # Provides SQLAlchemy ORM column mapping tools.

from app.database.base import Base  # Imports the shared SQLAlchemy base class.


class PasswordResetToken(Base):  # Defines the password-reset token database model.
    __tablename__ = "password_reset_tokens"  # Sets the PostgreSQL table name.

    id: Mapped[int] = mapped_column(primary_key=True)  # Stores the unique primary key.

    token_hash: Mapped[str] = mapped_column(
        String(64),  # Stores the 64-character SHA-256 hash.
        unique=True,  # Prevents duplicate token hashes.
        index=True,  # Makes token-hash lookups faster.
        nullable=False  # Requires every record to have a token hash.
    )

    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id"),  # Links the reset token to its user.
        index=True,  # Makes user-based token lookups faster.
        nullable=False  # Every reset token must belong to a user.
    )

    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),  # Stores the expiry with timezone information.
        nullable=False  # Every token must have an expiry.
    )

    used_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),  # Stores when the token was consumed.
        nullable=True  # NULL means the token has not been used.
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),  # Stores when the reset request was created.
        server_default=func.now(),  # Lets PostgreSQL set the creation timestamp.
        nullable=False  # Every record must have a creation timestamp.
    )