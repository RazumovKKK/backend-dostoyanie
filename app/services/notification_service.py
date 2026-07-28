"""Notification creation, feed queries, and email dispatch orchestration."""

from typing import Optional, Sequence

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Notification, User
from app.models.notifications import NotificationType
from app.services import mail_service


async def create_notification(
    db: AsyncSession,
    *,
    user_id: int,
    type: NotificationType,
    title: str,
    body: Optional[str] = None,
    link: Optional[str] = None,
    dedup_key: Optional[str] = None,
    send_email: bool = True,
) -> Optional[Notification]:
    """
    Creates a notification. If dedup_key is set and one already exists, no
    duplicate is made. Optionally sends an email (if the user has an email and
    SMTP is configured).
    """
    if dedup_key is not None:
        exists_stmt = select(Notification.id).where(
            Notification.user_id == user_id,
            Notification.type == type,
            Notification.dedup_key == dedup_key,
        )
        if (await db.execute(exists_stmt)).first() is not None:
            return None

    n = Notification(
        user_id=user_id, type=type, title=title, body=body,
        link=link, dedup_key=dedup_key,
    )
    db.add(n)
    await db.flush()

    if send_email:
        user = await db.get(User, user_id)
        email = getattr(user, "email", None)
        if email:
            sent = await mail_service.send_email(
                to=email, subject=title, body_text=body or title,
                link=link,
            )
            if sent:
                n.emailed = True

    await db.commit()
    await db.refresh(n)
    return n


async def bulk_notify(
    db: AsyncSession,
    *,
    user_ids: Sequence[int],
    type: NotificationType,
    title: str,
    body: Optional[str] = None,
    link: Optional[str] = None,
    dedup_key: Optional[str] = None,
    send_email: bool = True,
) -> int:
    """Create the same notification for many users. Returns the number created."""
    created = 0
    for uid in user_ids:
        n = await create_notification(
            db, user_id=uid, type=type, title=title, body=body,
            link=link, dedup_key=dedup_key, send_email=send_email,
        )
        if n is not None:
            created += 1
    return created


# ── Feed (notification bell) ──────────────────────────────────────────────

async def list_for_user(db: AsyncSession, user_id: int, *, limit: int = 30) -> list[Notification]:
    stmt = (
        select(Notification)
        .where(Notification.user_id == user_id)
        .order_by(Notification.created_at.desc())
        .limit(limit)
    )
    return list((await db.execute(stmt)).scalars().all())


async def unread_count(db: AsyncSession, user_id: int) -> int:
    stmt = select(func.count(Notification.id)).where(
        Notification.user_id == user_id, Notification.is_read.is_(False)
    )
    return int((await db.execute(stmt)).scalar_one())


async def mark_read(db: AsyncSession, user_id: int, notification_id: int) -> bool:
    n = await db.get(Notification, notification_id)
    if n is None or n.user_id != user_id:
        return False
    n.is_read = True
    await db.commit()
    return True


async def mark_all_read(db: AsyncSession, user_id: int) -> int:
    res = await db.execute(
        update(Notification)
        .where(Notification.user_id == user_id, Notification.is_read.is_(False))
        .values(is_read=True)
    )
    await db.commit()
    return res.rowcount or 0