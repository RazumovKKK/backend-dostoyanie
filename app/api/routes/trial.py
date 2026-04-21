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
from app.schemas.user import ChildListItem
from app.services import user_service

router = APIRouter()


class LinkChildrenRequest(BaseModel):
    child_ids: list[int]


# ---------- Trial status ----------


@router.get("/trial/status")
async def get_trial_status(current_user: CurrentUser):
    """
    Return the trial status for the current user.

    Frontend can use this to decide whether to show
    "buy courses for your children to continue" banner.

    Response fields:
      - is_novice: true if user has the NOVICE role
      - is_trial_active: true if trial period has NOT expired yet
      - is_trial_expired: true if trial period HAS expired
      - trial_expires_at: ISO datetime when trial ends (null if not novice)
      - days_remaining: float of days left (0 if expired, null if not novice)
    """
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
    """
    Public endpoint — returns a list of all registered students/novices
    so that a parent can pick their child(ren) during registration.

    Returns minimal info: id, full_name, grade, school.
    """
    children = await user_service.list_children_for_registration(db, search=search)
    result = []
    for child in children:
        if child.profile:
            result.append(
                ChildListItem(
                    id=child.id,
                    full_name=child.profile.full_name,
                    grade=child.profile.grade,
                    school=child.profile.school,
                )
            )
    return result


# ---------- Parent's linked children ----------


@router.get("/my-children", response_model=list[ChildListItem])
async def get_my_children(
    current_user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    """Return the children linked to the current parent user."""
    if current_user.role != UserRole.PARENT:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only parents can view linked children",
        )

    children = await user_service.get_children_of_parent(db, current_user.id)
    result = []
    for child in children:
        if child.profile:
            result.append(
                ChildListItem(
                    id=child.id,
                    full_name=child.profile.full_name,
                    grade=child.profile.grade,
                    school=child.profile.school,
                )
            )
    return result


# ---------- Link additional children (post-registration) ----------


@router.post("/my-children/link", response_model=list[ChildListItem])
async def link_children(
    payload: LinkChildrenRequest,  # <-- было child_ids: list[int]
    current_user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    if current_user.role != UserRole.PARENT:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only parents can link children",
        )

    await user_service.link_parent_to_children(
        db, current_user, payload.child_ids
    )  # <-- payload.child_ids
    await db.commit()

    children = await user_service.get_children_of_parent(db, current_user.id)
    result = []
    for child in children:
        if child.profile:
            result.append(
                ChildListItem(
                    id=child.id,
                    full_name=child.profile.full_name,
                    grade=child.profile.grade,
                    school=child.profile.school,
                )
            )
    return result


@router.delete("/my-children/{child_id}", status_code=status.HTTP_204_NO_CONTENT)
async def unlink_child(
    child_id: int,
    current_user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    """Remove a parent-child link."""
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
