"""Email delivery via SMTP with a log-only fallback when SMTP is unconfigured."""

import asyncio
import logging
import smtplib
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from email.utils import formataddr

from app.core.config import settings

logger = logging.getLogger("mail")


def _send_sync(to: str, subject: str, body_text: str, link: str | None) -> bool:
    if not settings.SMTP_HOST:
        logger.info("[MAIL:log-only] to=%s subject=%s body=%s link=%s",
                    to, subject, body_text, link)
        return False

    msg = MIMEMultipart("alternative")
    msg["Subject"] = subject
    msg["From"] = formataddr((settings.SMTP_FROM_NAME, settings.SMTP_FROM))
    msg["To"] = to

    full_link = ""
    if link:
        url = link if link.startswith("http") else f"{settings.PUBLIC_BASE_URL}{link}"
        full_link = f"\n\nОткрыть: {url}"

    text = f"{body_text}{full_link}"
    html = f"<p>{body_text}</p>"
    if link:
        url = link if link.startswith("http") else f"{settings.PUBLIC_BASE_URL}{link}"
        html += f'<p><a href="{url}">Открыть в приложении</a></p>'

    msg.attach(MIMEText(text, "plain", "utf-8"))
    msg.attach(MIMEText(html, "html", "utf-8"))

    try:
        with smtplib.SMTP(settings.SMTP_HOST, settings.SMTP_PORT, timeout=15) as server:
            if settings.SMTP_USE_TLS:
                server.starttls()
            if settings.SMTP_USER:
                server.login(settings.SMTP_USER, settings.SMTP_PASSWORD)
            server.sendmail(settings.SMTP_FROM, [to], msg.as_string())
        logger.info("[MAIL:sent] to=%s subject=%s", to, subject)
        return True
    except Exception as exc:  # noqa: BLE001
        logger.error("[MAIL:error] to=%s subject=%s err=%s", to, subject, exc)
        return False


async def send_email(to: str, subject: str, body_text: str, link: str | None = None) -> bool:
    """Async wrapper: SMTP runs in a separate thread."""
    return await asyncio.to_thread(_send_sync, to, subject, body_text, link)