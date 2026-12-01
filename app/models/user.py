from datetime import datetime

from sqlalchemy import Boolean, DateTime, String, func
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base


class User(Base):
    
    __tablename__ = "users"
    
    id: Mapped[int] = mapped_column(primary_key=True)
    
    email: Mapped[str] = mapped_column(
        String(255),
        unique=True,
        index=True,
        nullable=False
    )
    
    first_name: Mapped[str] = mapped_column(
        String(100),
        nullable=False
    )

    last_name: Mapped[str] = mapped_column(
            String(100),
            nullable=False
        )
    
    password_hash: Mapped[str] = mapped_column(
        String(255),
        nullable=False
    )
    
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        nullable=False
    )

    is_verified: Mapped[bool] = mapped_column(
    Boolean,
    default=False,
    nullable=False
    )
    
    verification_expires_at: Mapped[datetime | None] = mapped_column(  # Store the verification deadline.
    DateTime(timezone=True),  # Store the deadline with timezone information.
    nullable=True  # Allow NULL for verified users or existing records.
    )

    verification_email_last_sent_at: Mapped[datetime | None] = mapped_column(  # Store when the last verification email was sent.
    DateTime(timezone=True),  # Store the timestamp with timezone information.
    nullable=True  # Allow NULL for users who have not received a verification email.
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False
    )

    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False
    )
    
    
    verification_resend_count: Mapped[int] = mapped_column(
    default=0,  # Start with zero resend attempts
    nullable=False  # Always maintain a resend count
    )

    verification_email_last_requested_at: Mapped[datetime | None] = mapped_column(
    DateTime(timezone=True),  # Store the request time with timezone information
    nullable=True  # NULL means no resend has been requested
    )
    
    verification_token_jti: Mapped[str | None] = mapped_column(
    String(36),  # Store the unique JWT ID (UUID)
    nullable=True  # Allow existing users to have no token ID
    )
    