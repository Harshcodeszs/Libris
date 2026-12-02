"""Librarian read models that omit account credentials and MFA secrets."""

from datetime import datetime
from typing import Literal

import re

from pydantic import BaseModel, ConfigDict, Field, field_validator

class LibrarianDetailsIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    first_name: str = Field(min_length=1, max_length=100)
    last_name: str = Field(min_length=1, max_length=100)
    email: str = Field(min_length=3, max_length=255)

    @field_validator("first_name", "last_name", mode="before")
    @classmethod
    def trim_name(cls, value):
        return value.strip() if isinstance(value, str) else value

    @field_validator("email", mode="before")
    @classmethod
    def normalize_email(cls, value):
        return value.strip().lower() if isinstance(value, str) else value

    @field_validator("email")
    @classmethod
    def validate_email(cls, value: str) -> str:
        if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", value):
            raise ValueError("Enter a valid email address")
        return value


class LibrarianCreateIn(LibrarianDetailsIn):
    temporary_password: str


class LibrarianUpdateIn(LibrarianDetailsIn):
    temporary_password: str | None = None


class LibrarianRead(BaseModel):
    librarian_id: int
    first_name: str
    last_name: str
    email: str
    role: Literal["Librarian", "Superlibrarian"]
    created_at: datetime
    must_change_password: bool
    processed_loan_count: int


class StaffLibrarianRead(LibrarianRead):
    is_active: bool


class LibrarianPage(BaseModel):
    items: list[StaffLibrarianRead]
    total: int
    limit: int
    offset: int
