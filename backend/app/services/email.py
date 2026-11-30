"""Configured transactional delivery; local sink remains the default."""

import json
from functools import lru_cache
from typing import Protocol
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import HTTPRedirectHandler, Request, build_opener

from fastapi import Depends

from app.core.config import EmailSettings, get_email_settings


class EmailSender(Protocol):
    def send_link(self, email: str, purpose: str, raw_token: str) -> None: ...


class EmailDeliveryError(Exception):
    """Publicly safe failure; never include provider responses or tokens."""


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, request, fp, code, msg, headers, newurl):
        return None


class LocalEmailSender:
    def __init__(self) -> None:
        self.messages: list[tuple[str, str, str]] = []

    def send_link(self, email: str, purpose: str, raw_token: str) -> None:
        self.messages.append((email, purpose, raw_token))
        self.messages = self.messages[-50:]


class ResendEmailSender:
    def __init__(self, settings: EmailSettings) -> None:
        self._settings = settings

    def send_link(self, email: str, purpose: str, raw_token: str) -> None:
        subject, path = {
            "email_verification": ("Verify your email", "/verify-email"),
            "password_reset": ("Reset your password", "/reset-password"),
        }[purpose]
        link = f"{self._settings.email_link_base_url.rstrip('/')}{path}?token={quote(raw_token, safe='')}"
        payload = {
            "from": self._settings.email_from,
            "to": [email],
            "subject": subject,
            "text": f"Open this link to continue: {link}\nIf you did not request this, ignore this email.",
        }
        request = Request(
            "https://api.resend.com/emails", data=json.dumps(payload).encode("utf-8"),
            headers={
                "Authorization": f"Bearer {self._settings.resend_api_key.get_secret_value()}",
                "Content-Type": "application/json",
            },
            method="POST",
        )
        try:
            with build_opener(_NoRedirect()).open(request, timeout=5) as response:
                if not 200 <= response.status < 300:
                    raise EmailDeliveryError("Email delivery unavailable")
        except (HTTPError, URLError, TimeoutError, OSError):
            raise EmailDeliveryError("Email delivery unavailable") from None


@lru_cache
def _local_sender() -> LocalEmailSender:
    return LocalEmailSender()


def get_email_sender(settings: EmailSettings = Depends(get_email_settings)) -> EmailSender:
    if settings.email_provider == "resend":
        return ResendEmailSender(settings)
    return _local_sender()
