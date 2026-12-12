from datetime import datetime

from sqlalchemy import Boolean, DateTime, Index, String, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base
from app.models.user_role import UserRole


class User(Base):
    
    __tablename__ = "users"
    
    id: Mapped[int] = mapped_column(primary_key=True)
    
    # Store the user's role; new accounts default to USER.
    role: Mapped[str] = mapped_column(
    String(20),
    default=UserRole.USER.value,
    server_default=UserRole.USER.value,
    nullable=False,
    )
    
    email: Mapped[str] = mapped_column(
    String(255),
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
    
    # Store the user's application password hash.
    # None means the user currently uses Google sign-in without an application password.
    password_hash: Mapped[str | None] = mapped_column(
    String(255),  # Store the hashed password as text.
    nullable=True,  # Allow the database field to be empty for Google-only users.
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
    
    # Track the number of email-change OTP resends within the 24-hour window.
    email_change_resend_count: Mapped[int] = mapped_column(
        default=0,
        nullable=False,
    )

    # Store when the current 24-hour resend counting window started.
    email_change_resend_window_started_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    # Store when the last email-change OTP was requested.
    email_change_last_requested_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    
    # Track the number of account-deletion OTP resends within the 24-hour window.
    account_deletion_resend_count: Mapped[int] = mapped_column(
    default=0,  # Set zero for new records created through SQLAlchemy.
    server_default="0",  # Let PostgreSQL set zero for existing and direct database inserts.
    nullable=False,  # Always maintain a resend count.
    )

    # Store when the current account-deletion resend window started.
    account_deletion_resend_window_started_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),  # Store the timestamp with timezone information.
        nullable=True,  # NULL means no resend window has started.
    )

    # Store when the last account-deletion OTP was requested.
    account_deletion_last_requested_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),  # Store the timestamp with timezone information.
        nullable=True,  # NULL means no account-deletion OTP was requested.
    )
    
    google_account = relationship(
    "GoogleAccount",
    back_populates="user",
    uselist=False, #uselist=False: Tells SQLAlchemy that this relationship returns one GoogleAccount object, not a list.
)
    # One user has one financial profile.
    financial_profile = relationship(
     "FinancialProfile",
    back_populates="user",
    uselist=False,
    )

    # One user can have multiple income sources.
    income_sources=relationship(
    "IncomeSource",
    back_populates="user",
    )
    
# Enforce case-insensitive uniqueness for user email addresses.
Index(
    "uq_users_email_lower",
    func.lower(User.email),
    unique=True,
)    

