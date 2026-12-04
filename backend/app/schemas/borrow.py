"""Borrowing history with narrow role-specific related-entity projections."""

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class BorrowBook(BaseModel):
    book_id: int
    title: str
    author: str
    category: str
    status: Literal["Available", "Borrowed", "Lost", "Damaged"]
    is_deleted: bool


class BorrowStudent(BaseModel):
    student_id: int
    first_name: str
    last_name: str


class StaffBorrowStudent(BorrowStudent):
    email: str


class BorrowLibrarian(BaseModel):
    librarian_id: int
    first_name: str
    last_name: str
    role: Literal["Librarian", "Superlibrarian"]
    is_deleted: bool


class StudentBorrowRead(BaseModel):
    borrow_id: int
    student_id: int
    book_id: int
    processed_by_id: int | None
    status: Literal["pending", "active", "returned", "cancelled", "rejected"]
    request_date: datetime
    borrow_date: datetime | None
    approved_date: datetime | None
    due_date: datetime | None
    return_date: datetime | None
    cancelled_date: datetime | None
    rejected_date: datetime | None
    rejection_reason: str | None
    book: BorrowBook
    student: BorrowStudent
    librarian: BorrowLibrarian | None


class StaffBorrowRead(StudentBorrowRead):
    student: StaffBorrowStudent


class BorrowPage(BaseModel):
    items: list[StudentBorrowRead]
    total: int
    limit: int
    offset: int


class StaffBorrowPage(BaseModel):
    items: list[StaffBorrowRead]
    total: int
    limit: int
    offset: int


class StaffOverdueSummary(BaseModel):
    total: int
    as_of_date: date
    items: list[StaffBorrowRead]


class BorrowRequestIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    book_id: int = Field(ge=1)


class DeskBorrowIn(BorrowRequestIn):
    student_id: int = Field(ge=1)


class RejectBorrowIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reason: str | None = Field(default=None, max_length=500)

    @field_validator("reason")
    @classmethod
    def nonblank_reason(cls, value: str | None) -> str | None:
        if value is not None and not value.strip():
            raise ValueError("Reason cannot be blank")
        return value.strip() if value is not None else None


class EmptyBorrowIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
