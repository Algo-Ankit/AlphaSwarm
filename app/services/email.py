"""
Transactional email dispatch (Brevo HTTP API, else SendGrid).

Brevo is tried first: it works over HTTPS, so it runs on hosts that block SMTP
ports (Render's free tier), and its free plan needs no domain (ADR-017).

Replaces the old console-print stubs. When ``sendgrid_api_key`` is unset (local
dev / CI) every send degrades gracefully to a single ``logger.info`` line so the
rest of the app behaves identically with or without SendGrid configured.

Sends are best-effort: a delivery failure NEVER propagates into the caller's
request/transaction. Email is a side-channel, not part of the critical path.

The SendGrid SDK is synchronous; ``send_email`` runs it in a thread so it never
blocks the asyncio event loop. Worker (sync) callers can use ``send_email_sync``.
"""

from __future__ import annotations

import asyncio
import logging

from app.core.config import get_settings

logger = logging.getLogger(__name__)


def _render_welcome(display_name: str) -> tuple[str, str]:
    subject = "Welcome to AlphaSwarm — verify your account"
    html = f"""
    <h2>Welcome aboard, {display_name}!</h2>
    <p>Your AlphaSwarm account is ready. You can now build strategies, run
    backtests, and paper-trade across global and Indian markets.</p>
    <p>To deploy <strong>live</strong> agents on NSE/BSE or US markets, upgrade to
    the <strong>Quant Tier</strong> from your dashboard.</p>
    <p>Happy trading,<br/>The AlphaSwarm Team</p>
    """
    return subject, html


def _render_rebalance_approval(strategy_name: str, body_text: str) -> tuple[str, str]:
    subject = f"Action required: rebalance approval for “{strategy_name}”"
    html = f"""
    <h2>Rebalance approval required</h2>
    <p>{body_text}</p>
    <p>Your AI co-pilot will <strong>not</strong> execute this rebalance until you
    approve it. Open the AlphaSwarm notification center to review and approve.</p>
    <p>— AlphaSwarm</p>
    """
    return subject, html


def _render_password_reset(display_name: str, reset_link: str) -> tuple[str, str]:
    subject = "Reset your AlphaSwarm password"
    html = f"""
    <h2>Password reset requested</h2>
    <p>Hi {display_name}, we received a request to reset your AlphaSwarm password.</p>
    <p><a href="{reset_link}">Click here to choose a new password</a> — this link
    expires in 30 minutes and can be used once.</p>
    <p>If you didn't request this, you can safely ignore this email; your
    password will not change.</p>
    <p>— AlphaSwarm</p>
    """
    return subject, html


def _render_verify_email(display_name: str, verify_link: str) -> tuple[str, str]:
    subject = "Verify your AlphaSwarm email"
    html = f"""
    <h2>Confirm it's you</h2>
    <p>Hi {display_name}, please confirm this email address for your AlphaSwarm
    account.</p>
    <p><a href="{verify_link}">Verify my email</a> — the link expires in 7 days.</p>
    <p>If you didn't create an AlphaSwarm account, ignore this email.</p>
    <p>— AlphaSwarm</p>
    """
    return subject, html


def _render_login_otp(code: str) -> tuple[str, str]:
    subject = f"{code} is your AlphaSwarm login code"
    html = f"""
    <h2>Your login code</h2>
    <p>Use this one-time code to sign in to AlphaSwarm:</p>
    <p style="font-size:28px;font-weight:800;letter-spacing:6px;margin:16px 0">{code}</p>
    <p>It expires in 10 minutes and can be used once. If you didn't try to sign
    in, you can ignore this email.</p>
    <p>— AlphaSwarm</p>
    """
    return subject, html


BREVO_URL = "https://api.brevo.com/v3/smtp/email"


def _send_brevo(api_key: str, to_email: str, subject: str, html: str) -> bool:
    import httpx

    settings = get_settings()
    payload = {
        "sender": {"email": settings.email_from, "name": settings.email_from_name},
        "to": [{"email": to_email}],
        "replyTo": {"email": settings.email_from},
        "subject": subject,
        "htmlContent": html,
    }
    try:
        resp = httpx.post(
            BREVO_URL,
            json=payload,
            headers={"api-key": api_key, "accept": "application/json"},
            timeout=15,
        )
    except httpx.HTTPError as exc:
        logger.warning("Brevo send failed for %s: %s", to_email, exc)
        return False
    if 200 <= resp.status_code < 300:
        return True
    logger.warning("Brevo returned HTTP %s for %s: %s", resp.status_code, to_email, resp.text)
    return False


def send_email_sync(to_email: str, subject: str, html: str) -> bool:
    """
    Blocking dispatch: Brevo if configured, else SendGrid, else a log stub.
    Returns True if accepted (2xx) or stubbed. Never raises.
    """
    settings = get_settings()
    if settings.brevo_api_key:
        return _send_brevo(settings.brevo_api_key, to_email, subject, html)

    api_key = settings.sendgrid_api_key
    if not api_key:
        logger.info(
            "[email stub] to=%s subject=%r (no provider — set BREVO_API_KEY or SENDGRID_API_KEY)",
            to_email,
            subject,
        )
        return True

    try:
        from sendgrid import SendGridAPIClient
        from sendgrid.helpers.mail import Content, Email, Mail, To

        message = Mail(
            from_email=Email(settings.email_from, settings.email_from_name),
            to_emails=To(to_email),
            subject=subject,
            html_content=Content("text/html", html),
        )
        resp = SendGridAPIClient(api_key).send(message)
        if 200 <= resp.status_code < 300:
            return True
        logger.warning("SendGrid returned HTTP %s for %s", resp.status_code, to_email)
        return False
    except Exception as exc:  # pragma: no cover - network/SDK errors
        logger.warning("SendGrid send failed for %s: %s", to_email, exc)
        return False


async def send_email(to_email: str, subject: str, html: str) -> bool:
    """Async wrapper — runs the blocking SDK in a worker thread."""
    return await asyncio.to_thread(send_email_sync, to_email, subject, html)


async def send_welcome_email(to_email: str, display_name: str) -> bool:
    subject, html = _render_welcome(display_name)
    return await send_email(to_email, subject, html)


async def send_rebalance_approval_email(to_email: str, strategy_name: str, body_text: str) -> bool:
    subject, html = _render_rebalance_approval(strategy_name, body_text)
    return await send_email(to_email, subject, html)


async def send_password_reset_email(to_email: str, display_name: str, reset_link: str) -> bool:
    subject, html = _render_password_reset(display_name, reset_link)
    return await send_email(to_email, subject, html)


async def send_verify_email(to_email: str, display_name: str, verify_link: str) -> bool:
    subject, html = _render_verify_email(display_name, verify_link)
    return await send_email(to_email, subject, html)


async def send_login_otp_email(to_email: str, code: str) -> bool:
    subject, html = _render_login_otp(code)
    return await send_email(to_email, subject, html)
