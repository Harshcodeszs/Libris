"""Public-to-authenticated-users book copy read models."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class BookDetailsIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=1, max_length=255)
    author: str = Field(min_length=1, max_length=255)
    category: str = Field(min_length=1, max_length=100)

    @field_validator("title", "author", "category", mode="before")
    @classmethod
    def trim_text(cls, value):
        return value.strip() if isinstance(value, str) else value


class BookCreateIn(BookDetailsIn):
    status: Literal["Available", "Lost", "Damaged"] = "Available"


class BookUpdateIn(BookDetailsIn):
    # Omitted status retains the current status, including Borrowed.
    status: Literal["Available", "Borrowed", "Lost", "Damaged"] | None = None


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
