"""Email service — sends transactional emails via SMTP.

Configured entirely from environment variables. In development, points to
Mailpit (shared_tools_net). In production, swap SMTP settings to any relay.

Cyclomatic complexity annotations are included per function.
Algorithmic complexity annotations are included per function.
"""
from __future__ import annotations

import logging
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText

import aiosmtplib

from app.config import get_settings

_logger = logging.getLogger(__name__)
_settings = get_settings()


async def send_email(
    to: str,
    subject: str,
    html_body: str,
    text_body: str | None = None,
) -> None:
    """Send an email via the configured SMTP server.

    Uses STARTTLS only when LCOH_SMTP_USE_TLS=true (default false for dev).
    Raises on connection or authentication failure — callers should handle.

    # Cyclomatic complexity: 2
    # Algorithmic complexity: O(1)
    """
    message = MIMEMultipart("alternative")
    message["From"] = _settings.email_from
    message["To"] = to
    message["Subject"] = subject

    if text_body:
        message.attach(MIMEText(text_body, "plain", "utf-8"))
    message.attach(MIMEText(html_body, "html", "utf-8"))

    await aiosmtplib.send(
        message,
        hostname=_settings.smtp_host,
        port=_settings.smtp_port,
        username=_settings.smtp_user or None,
        password=_settings.smtp_password or None,
        use_tls=_settings.smtp_use_tls,
        start_tls=_settings.smtp_start_tls,
    )
    _logger.info("Email sent to=%s subject=%r", to, subject)


async def send_password_reset_email(to: str, reset_url: str) -> None:
    """Send a password-reset link to the given address.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    subject = "Reset your LCOH Platform password"
    html_body = f"""
    <p>Hi,</p>
    <p>You requested a password reset for your LCOH Platform account.</p>
    <p>
      <a href="{reset_url}" style="
        background:#0d6efd;color:#fff;padding:10px 20px;
        text-decoration:none;border-radius:4px;display:inline-block;">
        Reset password
      </a>
    </p>
    <p>This link expires in 1 hour. If you did not request this, ignore this email.</p>
    """
    text_body = (
        f"Reset your password here: {reset_url}\n\n"
        "This link expires in 1 hour."
    )
    await send_email(to, subject, html_body, text_body)
