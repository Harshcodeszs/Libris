from datetime import datetime, timezone

import pyotp
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy.orm import Session

from app.api.deps import Principal, current_principal, full_principal, verify_origin
from app.core.config import AuthSettings, get_auth_settings
from app.core.security import (
    decrypt_mfa, encrypt_mfa, hash_password, valid_password, verify_password, verify_totp,
)
from app.db.session import get_db
from app.schemas.account import CurrentUser
from app.schemas.auth import (
    ChangePasswordIn, CodeIn, EmailIn, LoginIn, RegisterIn, ResetIn, TokenIn,
)
from app.services.accounts import (
    auth_throttle, login_credentials, register_student, request_password_reset, resend_verification,
    reset_password, verify_email,
)
from app.services.email import EmailDeliveryError, EmailSender, get_email_sender
from app.services.sessions import (
    clear_session_cookies, issue_session, require_csrf, revoke_sessions, set_session_cookies,
)

router = APIRouter(prefix="/auth", tags=["auth"], dependencies=[Depends(verify_origin)])


def throttle(request: Request, action: str) -> None:
    auth_throttle.check(f"{action}:{request.client.host if request.client else 'unknown'}")


@router.post("/register", status_code=202)
def register(
    data: RegisterIn, request: Request, db: Session = Depends(get_db),
    sender: EmailSender = Depends(get_email_sender),
):
    throttle(request, "register")
    try:
        register_student(db, data, sender)
    except EmailDeliveryError:
        raise HTTPException(503, "Email delivery unavailable; retry using resend verification") from None
    return {"message": "Check your email to verify your account"}


@router.post("/resend-verification", status_code=202)
def resend(
    data: EmailIn, request: Request, db: Session = Depends(get_db),
    sender: EmailSender = Depends(get_email_sender),
):
    throttle(request, "resend")
    try:
        resend_verification(db, data.email, sender)
    except EmailDeliveryError:
        pass
    return {"message": "If eligible, a verification link has been sent"}


@router.post("/verify-email")
def verify(data: TokenIn, request: Request, db: Session = Depends(get_db)):
    throttle(request, "verify")
    verify_email(db, data.token)
    return {"message": "Email verified"}


@router.post("/forgot-password", status_code=202)
def forgot(
    data: EmailIn, request: Request, db: Session = Depends(get_db),
    sender: EmailSender = Depends(get_email_sender),
):
    throttle(request, "forgot")
    try:
        request_password_reset(db, data.email, sender)
    except EmailDeliveryError:
        pass
    return {"message": "If eligible, a reset link has been sent"}


@router.post("/reset-password")
def reset(data: ResetIn, request: Request, db: Session = Depends(get_db)):
    throttle(request, "reset")
    reset_password(db, data.token, data.new_password)
    return {"message": "Password reset"}


@router.post("/login")
def login(
    data: LoginIn, request: Request, response: Response, db: Session = Depends(get_db),
    settings: AuthSettings = Depends(get_auth_settings),
):
    throttle(request, "login")
    account = login_credentials(db, data.email, data.password)
    if account.account_type == "Student":
        scope = "full"
    elif account.must_change_password:
        scope = "password_change"
    elif not account.mfa_enabled:
        scope = "mfa_enroll"
    else:
        scope = "mfa_pending"
    token, age = issue_session(db, account.account_id, scope, settings)
    db.commit()
    set_session_cookies(response, token, age, settings)
    return {"next_step": scope}


@router.get("/me", response_model=CurrentUser)
def me(principal: Principal = Depends(full_principal)):
    return CurrentUser(
        account_id=principal.account.account_id, profile_id=(
            principal.profile.student_id if principal.role == "Student"
            else principal.profile.librarian_id
        ),
        email=principal.account.email, role=principal.role,
        must_change_password=principal.account.must_change_password,
    )


@router.post("/logout")
def logout(
    request: Request, response: Response, principal: Principal = Depends(current_principal),
    db: Session = Depends(get_db),
):
    require_csrf(request)
    principal.session.revoked_at = datetime.now(timezone.utc)
    db.commit()
    clear_session_cookies(response)
    return {"message": "Signed out"}


@router.post("/change-password")
def change_password(
    data: ChangePasswordIn, request: Request, response: Response,
    principal: Principal = Depends(current_principal), db: Session = Depends(get_db),
    settings: AuthSettings = Depends(get_auth_settings),
):
    require_csrf(request)
    if principal.scope not in {"full", "password_change"}:
        raise HTTPException(403, "Authentication incomplete")
    account = principal.account
    if not verify_password(data.current_password, account.password_hash):
        raise HTTPException(401, "Incorrect current password")
    if not valid_password(data.new_password) or data.new_password == data.current_password:
        raise HTTPException(422, "Choose a different valid password")
    account.password_hash = hash_password(data.new_password)
    account.must_change_password = False
    revoke_sessions(db, account.account_id)
    scope = "full" if account.account_type == "Student" else (
        "mfa_pending" if account.mfa_enabled else "mfa_enroll"
    )
    token, age = issue_session(db, account.account_id, scope, settings)
    db.commit()
    set_session_cookies(response, token, age, settings)
    return {"next_step": scope}


@router.post("/mfa/enroll")
def enroll(
    request: Request, principal: Principal = Depends(current_principal),
    db: Session = Depends(get_db), settings: AuthSettings = Depends(get_auth_settings),
):
    require_csrf(request)
    account = principal.account
    if principal.scope != "mfa_enroll" or account.account_type != "Staff" or (
        account.must_change_password or account.mfa_enabled
    ):
        raise HTTPException(403, "MFA enrollment unavailable")
    secret = (
        decrypt_mfa(account.mfa_secret, settings.mfa_encryption_key)
        if account.mfa_secret else pyotp.random_base32()
    )
    account.mfa_secret = encrypt_mfa(secret, settings.mfa_encryption_key)
    db.commit()
    return {"otpauth_uri": pyotp.TOTP(secret).provisioning_uri(name=account.email, issuer_name="Libris")}


@router.post("/mfa/confirm")
def confirm_mfa(
    data: CodeIn, request: Request, response: Response,
    principal: Principal = Depends(current_principal), db: Session = Depends(get_db),
    settings: AuthSettings = Depends(get_auth_settings),
):
    require_csrf(request)
    throttle(request, "mfa-confirm")
    account = principal.account
    if principal.scope != "mfa_enroll" or account.account_type != "Staff" or (
        account.must_change_password or account.mfa_enabled or not account.mfa_secret
    ):
        raise HTTPException(403, "MFA enrollment unavailable")
    if not verify_totp(decrypt_mfa(account.mfa_secret, settings.mfa_encryption_key), data.code):
        raise HTTPException(401, "Invalid verification code")
    account.mfa_enabled = True
    principal.session.revoked_at = datetime.now(timezone.utc)
    token, age = issue_session(db, account.account_id, "full", settings)
    db.commit()
    set_session_cookies(response, token, age, settings)
    return {"next_step": "full"}


@router.post("/mfa/verify")
def verify_mfa(
    data: CodeIn, request: Request, response: Response,
    principal: Principal = Depends(current_principal), db: Session = Depends(get_db),
    settings: AuthSettings = Depends(get_auth_settings),
):
    require_csrf(request)
    throttle(request, "mfa-verify")
    account = principal.account
    if principal.scope != "mfa_pending" or account.account_type != "Staff" or (
        account.must_change_password or not account.mfa_enabled or not account.mfa_secret
    ):
        raise HTTPException(403, "MFA verification unavailable")
    if not verify_totp(decrypt_mfa(account.mfa_secret, settings.mfa_encryption_key), data.code):
        raise HTTPException(401, "Invalid verification code")
    principal.session.revoked_at = datetime.now(timezone.utc)
    token, age = issue_session(db, account.account_id, "full", settings)
    db.commit()
    set_session_cookies(response, token, age, settings)
    return {"next_step": "full"}
