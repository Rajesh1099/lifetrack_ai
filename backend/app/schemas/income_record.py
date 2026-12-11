'''
Purpose: This file validates income transaction requests and defines the response structure.

We'll create three schemas:
- IncomeRecordCreate — when a user records received income.
- IncomeRecordUpdate — when a user edits an existing transaction.
- IncomeRecordResponse — what the API returns.
'''


from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    field_validator,
    model_validator,
)


# Distinguishes personal income from business revenue.
IncomeRecordType = Literal[
    "PERSONAL_INCOME",
    "BUSINESS_REVENUE",
]


class IncomeRecordCreate(BaseModel):
    """Validate data when a user records received income."""

    income_source_id: int = Field(gt=0)
    amount: Decimal = Field(gt=0, max_digits=14, decimal_places=2)
    income_type: IncomeRecordType
    received_date: date
    description: str | None = Field(default=None, max_length=1000)

    @field_validator("amount")
    @classmethod
    def validate_amount(cls, value: Decimal) -> Decimal:
        if not value.is_finite():
            raise ValueError("Amount must be a finite number.")

        return value

    @field_validator("description")
    @classmethod
    def validate_description(cls, value: str | None) -> str | None:
        if value is None:
            return value

        value = value.strip()
        return value or None


class IncomeRecordUpdate(BaseModel):
    """Validate partial updates to an existing income transaction."""

    income_source_id: int | None = Field(default=None, gt=0)
    amount: Decimal | None = Field(
        default=None,
        gt=0,
        max_digits=14,
        decimal_places=2,
    )
    income_type: IncomeRecordType | None = None
    received_date: date | None = None
    description: str | None = Field(default=None, max_length=1000)

    @field_validator("amount")
    @classmethod
    def validate_amount(cls, value: Decimal | None) -> Decimal | None:
        if value is None:
            return value

        if not value.is_finite():
            raise ValueError("Amount must be a finite number.")

        return value

    @field_validator("description")
    @classmethod
    def validate_description(cls, value: str | None) -> str | None:
        if value is None:
            return value

        value = value.strip()
        return value or None

    @model_validator(mode="after")
    def validate_update_fields(self):
        if not self.model_fields_set:
            raise ValueError("At least one field must be provided.")

        for field_name in self.model_fields_set:
            if getattr(self, field_name) is None:
                raise ValueError(f"{field_name} cannot be null.")

        return self


class IncomeRecordResponse(BaseModel):
    """Define the income transaction data returned by the API."""

    id: int
    income_source_id: int
    amount: Decimal
    income_type: IncomeRecordType
    received_date: date
    description: str | None
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)

