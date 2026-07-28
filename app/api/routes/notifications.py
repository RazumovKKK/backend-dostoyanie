"""Notification feed endpoints for the bell."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import CurrentUser
from app.db.session import get_db
from app.schemas.notifications import NotificationList
from app.services import notification_service

router = APIRouter()


@router.get("", response_model=NotificationList)
async def list_notifications(
    current_user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    limit: int = Query(30, ge=1, le=100),
):
    items = await notification_service.list_for_user(db, current_user.id, limit=limit)
    unread = await notification_service.unread_count(db, current_user.id)
    return {"items": items, "unread": unread}


@router.post("/{notification_id}/read", status_code=status.HTTP_204_NO_CONTENT)
async def mark_read(
    notification_id: int,
    current_user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    ok = await notification_service.mark_read(db, current_user.id, notification_id)
    if not ok:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Уведомление не найдено")


@router.post("/read-all")
async def mark_all_read(
    current_user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    n = await notification_service.mark_all_read(db, current_user.id)
    return {"marked": n}