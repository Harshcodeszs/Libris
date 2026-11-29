from pydantic import BaseModel, Field


class RegisterIn(BaseModel):
    email: str
    first_name: str = Field(min_length=2)
    last_name: str = Field(min_length=2)
    contact_number: str
    password: str


class EmailIn(BaseModel):
    email: str


class TokenIn(BaseModel):
    token: str


class ResetIn(TokenIn):
    new_password: str


class LoginIn(EmailIn):
    password: str


class ChangePasswordIn(BaseModel):
    current_password: str
    new_password: str


class CodeIn(BaseModel):
    code: str
