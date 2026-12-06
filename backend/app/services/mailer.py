"""Outgoing email for reflections (F7) and reminders (F6), over SMTP with TLS (D90).

Off until SMTP_HOST and MAIL_FROM are set; the app then shows the same content on screen. Every send is
logged in `calls` (kind "email"), without the address or the body.
"""

import logging
import smtplib
import ssl
from email.message import EmailMessage

from app.config import get_settings
from app.services.calls import record_call

log = logging.getLogger("recall.mailer")


class MailOff(Exception):
    pass


def send(to: str, subject: str, body: str) -> None:
    settings = get_settings()
    if not settings.mail_enabled:
        raise MailOff("email is not configured on this server")
    message = EmailMessage()
    message["From"] = settings.mail_from
    message["To"] = to
    message["Subject"] = subject
    message.set_content(body)
    with record_call("email", model="smtp"):
        with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=20) as server:
            server.starttls(context=ssl.create_default_context())
            if settings.smtp_user:
                server.login(settings.smtp_user, settings.smtp_password)
            server.send_message(message)
