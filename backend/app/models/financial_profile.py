
from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Integer,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base


class FinancialProfile(Base):
    __tablename__ = "financial_profiles"

    # Primary key for the financial profile.
    id: Mapped[int] = mapped_column(primary_key=True)

    # Each profile belongs to an existing user.
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    )

    # Default currency for the user's financial records.
    preferred_currency: Mapped[str] = mapped_column(
        String(3),
        nullable=False,
        default="INR",
        server_default="INR",
    )

    # Month when the user's financial year begins.
    # April (4) is the default for the Indian financial year.
    financial_year_start_month: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=4,
        server_default="4",
    )

    # Automatically records when the profile is created.
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    # Automatically updates when the profile is modified.
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    # Enforce one financial profile per user.
    __table_args__ = (
        UniqueConstraint(
            "user_id",
            name="uq_financial_profiles_user_id",
        ),
        CheckConstraint(
            "financial_year_start_month BETWEEN 1 AND 12",
            name="ck_financial_profiles_start_month",
        ),
    )

    # Allow navigation from a financial profile to its owning user.
    user = relationship(
        "User",
        back_populates="financial_profile",
    )
