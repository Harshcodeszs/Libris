from pydantic import BaseModel


class CurrentUser(BaseModel):
    account_id: int
    profile_id: int
    email: str
    role: str
    must_change_password: bool
