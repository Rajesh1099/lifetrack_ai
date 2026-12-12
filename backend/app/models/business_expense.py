'''Purpose: Store each business or freelance operating expense and associate it with the correct income source.

The model will enforce:
- Positive expense amounts.
- Only supported expense categories.
- A valid parent income source.
- Accurate monetary precision using Numeric(14,2).'''


from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Numeric,
    String,
    Text,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base


class BusinessExpense(Base):
    """
    Represents an operating expense associated with
    a business or freelance income source.
    """

    __tablename__ = "business_expenses"

    # Unique identifier for each business expense.
    id: Mapped[int] = mapped_column(primary_key=True)

    # Identifies the business or freelance income source.
    income_source_id: Mapped[int] = mapped_column(
        ForeignKey("income_sources.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )

    # Category of the business expense.
    category: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
    )

    # Expense amount with two decimal places.
    amount: Mapped[Decimal] = mapped_column(
        Numeric(14, 2),
        nullable=False,
    )

    # Date on which the expense occurred.
    expense_date: Mapped[date] = mapped_column(
        Date,
        nullable=False,
    )

    # Optional explanation of the expense.
    description: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )

    # Automatically records when the expense is created.
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    # Automatically updates when the expense is modified.
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    # Enforce valid categories and positive amounts.
    __table_args__ = (
        CheckConstraint(
            "category IN ("
            "'RENT', 'SALARIES', 'UTILITIES', "
            "'INTERNET_AND_PHONE', "
            "'SOFTWARE_AND_SUBSCRIPTIONS', "
            "'MARKETING_AND_ADVERTISING', "
            "'TRAVEL_AND_TRANSPORT', "
            "'OFFICE_SUPPLIES', 'EQUIPMENT', "
            "'MAINTENANCE', 'PROFESSIONAL_SERVICES', "
            "'TAXES_AND_FEES', 'OTHER'"
            ")",
            name="ck_business_expenses_category",
        ),
        CheckConstraint(
            "amount > 0",
            name="ck_business_expenses_amount_positive",
        ),
    )

    # Connects this expense to its income source.
    income_source = relationship(
        "IncomeSource",
        back_populates="business_expenses",
    )
