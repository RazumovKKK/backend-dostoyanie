"""Trial status and parent-child registration endpoints."""

from typing import Annotated, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel
from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import CurrentUser
from app.core.roles import UserRole
from app.db.session import get_db
from app.models import ParentChild
from app.schemas.user import ChildListItem, ClassGroupRef
from app.services import user_service

router = APIRouter()


class LinkChildrenRequest(BaseModel):
    child_ids: list[int]


def _child_to_item(child) -> ChildListItem:
    """Build a ChildListItem from a User+Profile (with class_group eager-loaded)."""
    cg = child.profile.class_group if child.profile and child.profile.class_group else None
    return ChildListItem(
        id=child.id,
        full_name=child.profile.full_name,
        class_group=ClassGroupRef.model_validate(cg) if cg else None,
        school=child.profile.school,
    )


# ---------- Trial status ----------


@router.get("/trial/status")
async def get_trial_status(current_user: CurrentUser):
    if current_user.role != UserRole.NOVICE:
        return {
            "is_novice": False,
            "is_trial_active": False,
            "is_trial_expired": False,
            "trial_expires_at": None,
            "days_remaining": None,
        }

    from datetime import datetime, timezone

    expires = current_user.trial_expires_at
    now = datetime.now(timezone.utc)

    if expires is None:
        days_remaining = 0.0
    else:
        delta = (expires - now).total_seconds()
        days_remaining = max(0.0, round(delta / 86400, 2))

    return {
        "is_novice": True,
        "is_trial_active": current_user.is_trial_active,
        "is_trial_expired": current_user.is_trial_expired,
        "trial_expires_at": expires,
        "days_remaining": days_remaining,
    }


# ---------- Children list for parent registration ----------


@router.get("/children", response_model=list[ChildListItem])
async def list_children_for_registration(
    db: Annotated[AsyncSession, Depends(get_db)],
    search: Optional[str] = Query(
        default=None,
        max_length=100,
        description="Filter by child name (partial match)",
    ),
):
    """Public endpoint — list of registered students/novices for parent selection."""
    children = await user_service.list_children_for_registration(db, search=search)
    return [_child_to_item(c) for c in children if c.profile]


# ---------- Parent's linked children ----------


@router.get("/my-children", response_model=list[ChildListItem])
async def get_my_children(
    current_user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    if current_user.role != UserRole.PARENT:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only parents can view linked children",
        )

    children = await user_service.get_children_of_parent(db, current_user.id)
    return [_child_to_item(c) for c in children if c.profile]


@router.post("/my-children/link", response_model=list[ChildListItem])
async def link_children(
    payload: LinkChildrenRequest,
    current_user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    if current_user.role != UserRole.PARENT:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only parents can link children",
        )

    await user_service.link_parent_to_children(db, current_user, payload.child_ids)
    await db.commit()

    children = await user_service.get_children_of_parent(db, current_user.id)
    return [_child_to_item(c) for c in children if c.profile]


@router.delete("/my-children/{child_id}", status_code=status.HTTP_204_NO_CONTENT)
async def unlink_child(
    child_id: int,
    current_user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    if current_user.role != UserRole.PARENT:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only parents can unlink children",
        )

    result = await db.execute(
        delete(ParentChild).where(
            ParentChild.parent_id == current_user.id,
            ParentChild.child_id == child_id,
        )
    )
    if result.rowcount == 0:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Link not found",
        )
    await db.commit()
