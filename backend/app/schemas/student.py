"""Student read responses; account secrets never appear in the payload."""

from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel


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
