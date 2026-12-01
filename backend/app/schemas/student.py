"""Student read responses; account secrets never appear in the payload."""

import re
from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, field_validator


class StudentProfileUpdateIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    first_name: str
    last_name: str
    contact_number: str

    @field_validator("first_name", "last_name")
    @classmethod
    def trim_name(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Name is required")
        return value

    @field_validator("contact_number")
    @classmethod
    def normalize_contact_number(cls, value: str) -> str:
        digits = re.sub(r"\D", "", value)
        if digits.startswith("639") and len(digits) == 12:
            digits = "0" + digits[2:]
        if not re.fullmatch(r"09\d{9}", digits):
            raise ValueError("Use an 11-digit Philippine mobile number")
        return digits


class StudentRead(BaseModel):
    student_id: int
    first_name: str
    last_name: str
    contact_number: str | None
    email: str
    email_verified: bool
    max_loan: int
    created_at: datetime
    active_count: int
    total_borrows: int
    unpaid_total: Decimal


class StaffStudentRead(StudentRead):
    is_active: bool


class StaffStudentPage(BaseModel):
    items: list[StaffStudentRead]
    total: int
    limit: int
    offset: int
