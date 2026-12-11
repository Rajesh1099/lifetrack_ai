#This file defines what clients are allowed to send when creating or updating an income source, and what the API returns.

'''
We need three schemas:
1. IncomeSourceCreate — validates new income-source requests.
2. IncomeSourceUpdate — validates partial updates.
3. IncomeSourceResponse — controls the response returned by the API.
'''


from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


# Only these income-source categories are currently supported.
IncomeSourceType = Literal[
    "SALARY",
    "BUSINESS",
    "FREELANCE",
    "RENTAL",
    "INVESTMENT",
    "OTHER",
]


class IncomeSourceCreate(BaseModel):
    """Validate data when a user creates an income source."""

    name: str = Field(min_length=1, max_length=100)
    source_type: IncomeSourceType
    description: str | None = Field(default=None, max_length=1000)

    @field_validator("name")
    @classmethod
    def validate_name(cls, value: str) -> str:
        value = value.strip()

        if not value:
            raise ValueError("Income source name cannot be empty.")

        return value

    @field_validator("description")
    @classmethod
    def validate_description(cls, value: str | None) -> str | None:
        if value is None:
            return value

        value = value.strip()
        return value or None


class IncomeSourceUpdate(BaseModel):
    """Validate partial updates to an existing income source."""

    name: str | None = Field(default=None, min_length=1, max_length=100)
    source_type: IncomeSourceType | None = None
    description: str | None = Field(default=None, max_length=1000)
    is_active: bool | None = None

    @field_validator("name")
    @classmethod
    def validate_name(cls, value: str | None) -> str | None:
        if value is None:
            return value

        value = value.strip()

        if not value:
            raise ValueError("Income source name cannot be empty.")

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


class IncomeSourceResponse(BaseModel):
    """Define the income-source data returned by the API."""

    id: int
    name: str
    source_type: IncomeSourceType
    description: str | None
    is_active: bool
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)
