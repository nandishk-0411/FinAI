"""OTP delivery. Without SMTP the code goes to the server log only, never into an API response."""

import smtplib
import sys
from email.message import EmailMessage
from typing import Protocol

from finai.config import Settings


class Mailer(Protocol):
    dev_note: str | None

    def send(self, to: str, subject: str, body: str) -> None: ...


class ConsoleMailer:
    dev_note = "Dev Mode: OTP logged on backend console"

    def send(self, to: str, subject: str, body: str) -> None:
        print(f"[finai dev mail] to={to} | {subject} | {body}", file=sys.stderr, flush=True)


class SmtpMailer:
    dev_note = None

    def __init__(self, cfg: Settings):
        self.cfg = cfg

    def send(self, to: str, subject: str, body: str) -> None:
        msg = EmailMessage()
        msg["From"], msg["To"], msg["Subject"] = self.cfg.smtp_from, to, subject
        msg.set_content(body)
        # TODO(security-pass): review SMTP secrets handling, retries, and bounce handling.
        with smtplib.SMTP(self.cfg.smtp_host, self.cfg.smtp_port, timeout=10) as s:
            s.starttls()
            if self.cfg.smtp_user:
                s.login(self.cfg.smtp_user, self.cfg.smtp_password)
            s.send_message(msg)


def make_mailer(cfg: Settings) -> Mailer:
    return SmtpMailer(cfg) if cfg.smtp_host else ConsoleMailer()
