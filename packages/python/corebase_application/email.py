"""SMTP recovery adapter, selected only by the outer deployment composition."""

# ruff: noqa: RUF001
# The Azerbaijani alphabet uses the dotless i.
import smtplib
import ssl
from email.message import EmailMessage
from urllib.parse import urlencode, urlsplit

from corebase_core import Settings


def send_recovery_email(
    settings: Settings, recipient: str, link: str, *, language: str = "en"
) -> None:
    message = EmailMessage()
    message["From"] = settings.smtp_from
    message["To"] = recipient
    if language == "az":
        message["Subject"] = "CoreBase parolunuzu təyin edin"
        message.set_content(
            "CoreBase parolunuzu təyin etmək üçün bu birdəfəlik keçiddən istifadə edin:\n\n"
            f"{link}\n\n"
            f"Keçid {settings.password_reset_minutes} dəqiqə ərzində etibarlıdır. "
            "Bu sorğunu siz göndərməmisinizsə, məktubu nəzərə almayın."
        )
    else:
        message["Subject"] = "Reset your CoreBase password"
        message.set_content(
            f"Reset your CoreBase password using this one-use link:\n\n{link}\n\n"
            f"It expires in {settings.password_reset_minutes} minutes. "
            "If you did not request this, ignore this email."
        )
    with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=20) as smtp:
        if settings.smtp_starttls:
            smtp.starttls(context=ssl.create_default_context())
        if settings.smtp_username:
            smtp.login(settings.smtp_username, settings.smtp_password.get_secret_value())
        smtp.send_message(message)


def recovery_configured(settings: Settings) -> bool:
    parsed = urlsplit(settings.public_url)
    return bool(
        settings.smtp_host
        and settings.smtp_from
        and parsed.hostname
        and parsed.scheme in ("http", "https")
        and not parsed.username
        and not parsed.query
        and not parsed.fragment
        and (settings.env != "production" or (parsed.scheme == "https" and settings.smtp_starttls))
    )


class SMTPPasswordRecovery:
    def __init__(self, settings: Settings, *, language: str = "en") -> None:
        self.settings = settings
        self.language = language

    def send(self, recipient: str, token: str, workspace: str) -> None:
        fields = {"workspace": workspace, "token": token}
        if self.language == "az":
            fields["lang"] = "az"
        link = f"{self.settings.public_url.rstrip('/')}/app/reset-password#" + urlencode(fields)
        send_recovery_email(self.settings, recipient, link, language=self.language)
