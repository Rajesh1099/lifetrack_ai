#This file represents individual income transactions. 
# It belongs to the Finance module and connects each transaction to an existing IncomeSource.

'''
Field	Purpose
id	Unique transaction ID
income_source_id	Identifies where the income came from
amount	Actual amount received
income_type	Distinguishes personal income from business revenue
received_date	Date the money was received
description	Optional transaction details
created_at	Record creation timestamp
updated_at	Last modification timestamp
'''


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
from sqlalchemy.orm import Mapped, mapped_column,relationship

from app.database.base import Base


class IncomeRecord(Base):
    """
    Represents an actual income transaction received by a user.

    Examples:
    - Monthly salary received.
    - Freelance payment received.
    - Business revenue received.

    IncomeSource stores where income comes from.
    IncomeRecord stores the actual amount and date.
    """

    __tablename__ = "income_records"

    # Unique identifier for each income transaction.
    id: Mapped[int] = mapped_column(primary_key=True)

    # Identifies the source associated with this transaction.
    # RESTRICT prevents deleting a source that has income history.
    income_source_id: Mapped[int] = mapped_column(
        ForeignKey("income_sources.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )

    # Exact monetary value. Avoid Float for financial data.
    amount: Mapped[Decimal] = mapped_column(
        Numeric(14, 2),
        nullable=False,
    )

    # Separates personal income from business revenue.
    income_type: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
    )

    # The date on which the money was actually received.
    received_date: Mapped[date] = mapped_column(
        Date,
        nullable=False,
    )

    # Optional details about this transaction.
    description: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )

    # Automatically records when this transaction is created.
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    # Automatically updates when this transaction is modified.
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    # Prevent invalid amounts and unsupported income classifications.
    __table_args__ = (
        CheckConstraint(
            "amount > 0",
            name="ck_income_records_amount_positive",
        ),
        CheckConstraint(
            "income_type IN ('PERSONAL_INCOME', 'BUSINESS_REVENUE')",
            name="ck_income_records_income_type",
        ),
    )
    
    # Navigate from an income record to its associated income source.
    income_source = relationship(
        "IncomeSource",
        back_populates="income_records",
    )

