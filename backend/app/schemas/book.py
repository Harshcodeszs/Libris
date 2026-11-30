"""Public-to-authenticated-users book copy read models."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel


class BookRead(BaseModel):
    book_id: int
    title: str
    author: str
    category: str
    status: Literal["Available", "Borrowed", "Lost", "Damaged"]
    created_at: datetime


class BookPage(BaseModel):
    items: list[BookRead]
    total: int
    limit: int
    offset: int
