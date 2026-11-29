"""Local-only delivery sink; no API endpoint exposes its contents."""

from functools import lru_cache


class LocalEmailSender:
    def __init__(self) -> None:
        self.messages: list[tuple[str, str, str]] = []

    def send_link(self, email: str, purpose: str, raw_token: str) -> None:
        self.messages.append((email, purpose, raw_token))
        self.messages = self.messages[-50:]


@lru_cache
def get_email_sender() -> LocalEmailSender:
    return LocalEmailSender()
