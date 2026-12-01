"""Librarian read models that omit account credentials and MFA secrets."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel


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
