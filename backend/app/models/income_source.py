#An income source identifies where a user's money comes from.


from datetime import datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    String,
    Text,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column,relationship

from app.database.base import Base


class IncomeSource(Base):
    """
    Represents where a user's income comes from.

    Examples: salary, business, freelance, rental income.
    Actual income amounts will be stored separately in IncomeRecord.
    """

    __tablename__ = "income_sources"

    # Unique identifier for each income source.
    id: Mapped[int] = mapped_column(primary_key=True)

    # The user who owns this income source.
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    # Name provided by the user.
    name: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
    )

    # Category of income source.
    source_type: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
    )

    # Additional information about this income source.
    description: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )

    # Indicates whether this income source is currently active.
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
        server_default="true",
    )

    # Automatically records when this source is created.
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    # Automatically updates when this source is modified.
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )
    

    # Restrict source types to the supported categories.
    __table_args__ = (
        CheckConstraint(
            "source_type IN "
            "('SALARY', 'BUSINESS', 'FREELANCE', "
            "'RENTAL', 'INVESTMENT', 'OTHER')",
            name="ck_income_sources_source_type",
        ),
    )
    
    user = relationship(
        "User",
        back_populates="income_sources",
    )

    # One income source can have multiple income records.
    income_records = relationship(
        "IncomeRecord",
        back_populates="income_source",
    )
    
    business_expenses = relationship(
    "BusinessExpense",
    back_populates="income_source",
    )