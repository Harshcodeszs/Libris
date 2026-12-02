"""Student-owned profile updates via the approved PostgreSQL routine."""

from fastapi import HTTPException
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.models.account import Account
from app.models.student import Student
from app.schemas.student import StudentProfileUpdateIn


def update_own_student_profile(
    db: Session, account_id: int, student_id: int, data: StudentProfileUpdateIn,
) -> None:
    account = db.scalar(select(Account).where(
        Account.account_id == account_id,
    ).with_for_update())
    if account is None or not account.is_active or account.email_verified_at is None:
        raise HTTPException(403, "Student account is unavailable")
    if account.account_type != "Student":
        raise HTTPException(403, "Student account required")
    student = db.scalar(select(Student).where(
        Student.student_id == student_id,
    ).with_for_update())
    if student is None:
        raise HTTPException(404, "Student not found")
    if student.account_id != account_id:
        raise HTTPException(403, "Cannot edit another Student's profile")
    db.execute(text(
        "SELECT public.update_student_profile("
        ":student_id, :first_name, :last_name, :contact_number)"
    ), {
        "student_id": student_id,
        "first_name": data.first_name,
        "last_name": data.last_name,
        "contact_number": data.contact_number,
    }).scalar_one()
