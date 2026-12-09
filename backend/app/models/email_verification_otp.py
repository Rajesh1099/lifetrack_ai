
from datetime import datetime  # Import datetime for expiry and timestamp fields.

from sqlalchemy import DateTime, ForeignKey, Integer, String, func  # Import database column types.
from sqlalchemy.orm import Mapped, mapped_column  # Import SQLAlchemy typed column tools.

from app.database.base import Base  # Import the shared SQLAlchemy base class.


class EmailVerificationOTP(Base):
    # Define the database table for registration email-verification OTPs.
    __tablename__ = "email_verification_otps"

    id: Mapped[int] = mapped_column(primary_key=True)  # Unique record ID.

    otp_hash: Mapped[str] = mapped_column(
        String(64),  # Store the 64-character HMAC-SHA256 hash.
        index=True,  # Make OTP hash lookups faster.
        nullable=False,  # Every record must have an OTP hash.
    )

    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id"),  # Link the OTP to its user.
        index=True,  # Make user-based lookups faster.
        nullable=False,  # Every OTP must belong to a user.
    )

    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),  # Store the OTP expiry time with timezone.
        nullable=False,  # Every OTP must have an expiry.
    )

    used_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),  # Store when the OTP was consumed or invalidated.
        nullable=True,  # None means the OTP is still unused.
    )

    attempt_count: Mapped[int] = mapped_column(
        Integer,  # Store the number of incorrect OTP attempts.
        default=0,  # New OTP records start with zero failed attempts.
        server_default="0",  # Also apply zero when PostgreSQL inserts the record.
        nullable=False,  # Every record must have an attempt count.
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),  # Store when the OTP record was created.
        server_default=func.now(),  # Let PostgreSQL set the creation time.
        nullable=False,  # Every record must have a creation time.
    )
