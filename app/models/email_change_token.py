'''
It will store:
Field	Purpose
id	Unique record ID
user_id	Account requesting the change
new_email	Email awaiting verification
otp_hash	HMAC-SHA256 OTP hash
expires_at	Five-minute expiry
used_at	Whether OTP was consumed
attempt_count	Failed verification attempts
created_at	Creation timestamp
'''
from sqlalchemy import CheckConstraint

from datetime import datetime  # Used for expiry and creation timestamps

from sqlalchemy import DateTime, ForeignKey, Integer, String, func  # Database column types and SQL functions
from sqlalchemy.orm import Mapped, mapped_column  # SQLAlchemy typed model declarations

from app.database.base import Base  # Import the shared SQLAlchemy model base


class EmailChangeToken(Base):
    # Define the database table name.
    __tablename__ = "email_change_tokens"
    
    __table_args__ = (
        # Prevent negative OTP verification attempt counts.
        CheckConstraint(
            "attempt_count >= 0",
            name="ck_email_change_tokens_attempt_count",
        ),
    )

    # Unique ID for each email-change OTP record.
    id: Mapped[int] = mapped_column(primary_key=True)

    # ID of the user requesting the email change.
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id"),
        index=True,
        nullable=False,
    )

    # New email address awaiting verification.
    new_email: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
    )

    # Store only the HMAC-SHA256 hash, never the actual OTP.
    otp_hash: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
    )

    # Time after which the OTP becomes invalid.
    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
    )

    # Time when the OTP was successfully used; NULL means unused.
    used_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    # Number of incorrect OTP verification attempts.
    attempt_count: Mapped[int] = mapped_column(
        Integer,
        server_default="0",
        nullable=False,
    )

    # Automatically record when this OTP record was created.
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )




