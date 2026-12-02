"""Role-scoped recorded Fine data and unrecorded overdue projections."""

from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class FineStudent(BaseModel):
    student_id: int
    first_name: str
    last_name: str


class StaffFineStudent(FineStudent):
    email: str


class FineLibrarian(BaseModel):
    librarian_id: int
    first_name: str
    last_name: str
    role: Literal["Librarian", "Superlibrarian"]
    is_deleted: bool


class FineBorrow(BaseModel):
    borrow_id: int
    status: Literal["pending", "active", "returned", "cancelled", "rejected"]
    due_date: datetime | None
    return_date: datetime | None
    processor: FineLibrarian | None


class FineBook(BaseModel):
    book_id: int
    title: str
    author: str
    is_deleted: bool


class FineRead(BaseModel):
    fine_id: int
    borrow_id: int | None
    student_id: int
    settled_by: int | None
    amount: str
    reason: Literal["Overdue", "Damaged", "Lost"]
    status: Literal["unpaid", "paid", "waived"]
    issued_date: date
    paid_date: date | None
    waived_date: date | None
    student: FineStudent
    borrow: FineBorrow | None
    book: FineBook | None
    settled_by_librarian: FineLibrarian | None


class StaffFineRead(FineRead):
    student: StaffFineStudent


class RecordedTotals(BaseModel):
    unpaid: str
    paid: str
    waived: str
    unpaid_count: int
    paid_count: int
    waived_count: int


class FinePage(BaseModel):
    items: list[FineRead]
    total: int
    limit: int
    offset: int
    recorded_totals: RecordedTotals


class StaffFinePage(FinePage):
    items: list[StaffFineRead]


class OverdueEstimate(BaseModel):
    borrow: FineBorrow
    student: FineStudent
    book: FineBook
    due_date: datetime
    as_of_date: date
    days_late: int
    daily_rate: str
    estimated_amount: str


class StaffOverdueEstimate(OverdueEstimate):
    student: StaffFineStudent


class EstimatePage(BaseModel):
    items: list[OverdueEstimate]
    total: int
    limit: int
    offset: int
    as_of_date: date
    estimated_total: str


class StaffEstimatePage(EstimatePage):
    items: list[StaffOverdueEstimate]


class FineIssueIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    student_id: int = Field(ge=1)
    borrow_id: int | None = Field(default=None, ge=1)
    reason: Literal["Damaged", "Lost"]
    amount: str

    @field_validator("amount")
    @classmethod
    def valid_amount(cls, value: str) -> str:
        import re

        if not re.fullmatch(r"(?:0|[1-9][0-9]{0,7})(?:\.[0-9]{1,2})?", value):
            raise ValueError("Amount must have at most eight whole and two decimal digits")
        if Decimal(value) <= 0:
            raise ValueError("Amount must be greater than zero")
        return value


class FineSettlementIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
