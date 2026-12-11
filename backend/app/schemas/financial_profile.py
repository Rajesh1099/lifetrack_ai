
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class FinancialProfileCreate(BaseModel):
    # ISO 4217 three-letter currency code.
    preferred_currency: str = Field(
        default="INR",
        min_length=3,
        max_length=3,
        examples=["INR", "USD", "EUR"],
        description="Default currency for financial records.",
    )

    # April is the default starting month for the Indian financial year.
    financial_year_start_month: int = Field(
        default=4,
        ge=1,
        le=12,
        description="Month when the financial year begins (1-12).",
    )

    @field_validator("preferred_currency")
    @classmethod
    def validate_currency(cls, value: str) -> str:
        # Normalize currency codes to uppercase.
        value = value.strip().upper()

        # Accept exactly three alphabetic characters.
        if not value.isalpha():
            raise ValueError("Currency must contain exactly three letters.")

        return value


class FinancialProfileUpdate(BaseModel):
    # Both fields are optional because this is a PATCH request.
    preferred_currency: str | None = Field(
        default=None,
        min_length=3,
        max_length=3,
        examples=["INR", "USD", "EUR"],
    )

    financial_year_start_month: int | None = Field(
        default=None,
        ge=1,
        le=12,
    )

    @field_validator("preferred_currency")
    @classmethod
    def validate_currency(cls, value: str | None) -> str | None:
        if value is None:
            return value

        value = value.strip().upper()

        if not value.isalpha():
            raise ValueError("Currency must contain exactly three letters.")

        return value

    @model_validator(mode="after")
    def validate_update_fields(self):
        # Reject an empty PATCH request.
        if not self.model_fields_set:
            raise ValueError("At least one field must be provided.")

        # Reject explicit null values for non-nullable database fields.
        for field_name in self.model_fields_set:
            if getattr(self, field_name) is None:
                raise ValueError(f"{field_name} cannot be null.")

        return self


class FinancialProfileResponse(BaseModel):
    # Only expose the fields the client needs.
    id: int
    preferred_currency: str
    financial_year_start_month: int
    created_at: datetime
    updated_at: datetime

    # Allow Pydantic to read SQLAlchemy model attributes.
    model_config = ConfigDict(from_attributes=True)
