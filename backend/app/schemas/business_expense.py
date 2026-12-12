from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


BusinessExpenseCategory = Literal[
    "RENT",
    "SALARIES",
    "UTILITIES",
    "INTERNET_AND_PHONE",
    "SOFTWARE_AND_SUBSCRIPTIONS",
    "MARKETING_AND_ADVERTISING",
    "TRAVEL_AND_TRANSPORT",
    "OFFICE_SUPPLIES",
    "EQUIPMENT",
    "MAINTENANCE",
    "PROFESSIONAL_SERVICES",
    "TAXES_AND_FEES",
    "OTHER",
]


class BusinessExpenseBase(BaseModel):
    category: BusinessExpenseCategory
    amount: Decimal = Field(gt=0, max_digits=14, decimal_places=2)
    expense_date: date
    description: str | None = None


class BusinessExpenseCreate(BusinessExpenseBase):
    income_source_id: int


class BusinessExpenseUpdate(BaseModel):
    income_source_id: int | None = None
    category: BusinessExpenseCategory | None = None
    amount: Decimal | None = Field(
        default=None,
        gt=0,
        max_digits=14,
        decimal_places=2,
    )
    expense_date: date | None = None
    description: str | None = None


class BusinessExpenseResponse(BusinessExpenseBase):
    model_config = ConfigDict(from_attributes=True)

    id: int
    income_source_id: int
    created_at: datetime
    updated_at: datetime