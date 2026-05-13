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


async def send_subscription_activated_email(
    to: str, tier_name: str, expires_at: "datetime"
) -> None:
    """Send subscription activation confirmation.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    from datetime import datetime  # already imported at module level; here for clarity
    exp_str = expires_at.strftime("%Y-%m-%d")
    subject = "Your Calicat subscription is active!"
    html_body = (
        f"<p>Your <strong>{tier_name}</strong> plan subscription is now active.</p>"
        f"<p>Access until: <strong>{exp_str}</strong></p>"
        f'<p><a href="{_settings.app_base_url}/dashboard">Go to dashboard →</a></p>'
    )
    text_body = f"Your {tier_name} subscription is active. Access until: {exp_str}."
    await send_email(to, subject, html_body, text_body)


async def send_subscription_renewed_email(
    to: str, tier_name: str, expires_at: "datetime"
) -> None:
    """Send subscription renewal confirmation.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    exp_str = expires_at.strftime("%Y-%m-%d")
    subject = f"Your {tier_name} subscription was renewed"
    html_body = (
        f"<p>Your <strong>{tier_name}</strong> plan subscription was renewed.</p>"
        f"<p>Next renewal: <strong>{exp_str}</strong></p>"
    )
    text_body = f"Your {tier_name} subscription was renewed. Next renewal: {exp_str}."
    await send_email(to, subject, html_body, text_body)


async def send_payment_failed_email(to: str, tier_name: str) -> None:
    """Send payment failure alert.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    subject = "Payment issue — Calicat"
    html_body = (
        f"<p>We couldn't process the payment for your <strong>{tier_name}</strong> plan.</p>"
        "<p>Please update your payment method to keep your access.</p>"
    )
    text_body = f"We couldn't process the payment for your {tier_name} plan. Please update your payment method."
    await send_email(to, subject, html_body, text_body)


async def send_subscription_cancelled_email(
    to: str, tier_name: str, access_until: "datetime"
) -> None:
    """Send subscription cancellation confirmation.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    until_str = access_until.strftime("%Y-%m-%d")
    subject = f"Your {tier_name} subscription was cancelled"
    html_body = (
        f"<p>Your <strong>{tier_name}</strong> plan subscription was cancelled.</p>"
        f"<p>You have access until: <strong>{until_str}</strong></p>"
        "<p>After that date, your account will revert to the Free plan.</p>"
    )
    text_body = f"Your {tier_name} subscription was cancelled. Access until: {until_str}."
    await send_email(to, subject, html_body, text_body)


async def send_expiry_reminder_email(
    to: str, tier_name: str, expires_at: "datetime"
) -> None:
    """Send 5-day expiry reminder.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    exp_str = expires_at.strftime("%Y-%m-%d")
    subject = f"Your {tier_name} plan expires in 5 days"
    html_body = (
        f"<p>Your <strong>{tier_name}</strong> plan expires on <strong>{exp_str}</strong>.</p>"
        "<p>Renew your subscription so you don't lose access.</p>"
        f'<p><a href="{_settings.app_base_url}/billing/upgrade">Renew plan →</a></p>'
    )
    text_body = (
        f"Your {tier_name} plan expires on {exp_str}. "
        f"Renew at: {_settings.app_base_url}/billing/upgrade"
    )
    await send_email(to, subject, html_body, text_body)
