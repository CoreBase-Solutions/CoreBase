"""The replaceable SMTP adapter requires verified TLS before credentials."""

import smtplib
import ssl

from corebase_application import email
from corebase_core import Settings


def test_smtp_delivery_uses_tls_and_fragment_link(monkeypatch):
    calls: list[object] = []
    messages = []

    class SMTP:
        def __init__(self, host, port, timeout):
            calls.append((host, port, timeout))

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def starttls(self, context):
            assert context.verify_mode == ssl.CERT_REQUIRED
            assert context.check_hostname
            calls.append("tls")

        def login(self, username, password):
            calls.append("login")

        def send_message(self, message):
            calls.append("send")
            messages.append(message)

    monkeypatch.setattr(smtplib, "SMTP", SMTP)
    settings = Settings(
        env="test",
        smtp_host="smtp.example.test",
        smtp_from="accounts@example.test",
        smtp_username="account",
        smtp_password="smtp-secret",
        public_url="https://corebase.example.test",
    )
    assert email.recovery_configured(settings)
    email.SMTPPasswordRecovery(settings).send("user@example.test", "opaque-token", "tenant")
    assert calls[1:] == ["tls", "login", "send"]
    content = messages[0].get_content()
    assert "/app/reset-password#workspace=tenant&token=opaque-token" in content
    assert "smtp-secret" not in messages[0].as_string()
    email.SMTPPasswordRecovery(settings, language="az").send(
        "user@example.test", "opaque-token", "tenant"
    )
    localized = messages[1]
    assert str(localized["Subject"]) == "CoreBase parolunuzu təyin edin"
    assert "birdəfəlik keçid" in localized.get_content()
    assert (
        "/app/reset-password#workspace=tenant&token=opaque-token&lang=az" in localized.get_content()
    )
    assert not email.recovery_configured(
        settings.model_copy(update={"env": "production", "smtp_starttls": False})
    )
