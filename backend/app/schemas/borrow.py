"""Borrowing history with narrow role-specific related-entity projections."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel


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
