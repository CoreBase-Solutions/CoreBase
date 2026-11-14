"""A minimal delivery port; shared code knows no SMTP implementation."""

from typing import Protocol


class PasswordRecoveryDelivery(Protocol):
    def send(self, recipient: str, token: str, workspace: str) -> None: ...
