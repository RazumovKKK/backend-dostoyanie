"""Curriculum topics endpoints."""

from typing import Annotated

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import CurrentUser, require_admin_or_teacher
from app.core.config import settings
from app.core.roles import UserRole
from app.db.session import get_db
from app.schemas.curriculum import TopicCreate, TopicUpdate, TopicNode
from app.services import curriculum_service, storage_service

router = APIRouter()


def _is_admin(user) -> bool:
    return user.role in (UserRole.ADMIN, UserRole.DEPUTY_ADMIN, UserRole.SUPERADMIN)


def _assert_can_edit_subject(user, subject_id: int):
    """
    A teacher may edit topics only for their own subject (Profile.subject_id).
    An admin may edit any. If the teacher has no subject set, access is denied.
    """
    if _is_admin(user):
        return
    if user.role == UserRole.TEACHER:
        own_subject = getattr(getattr(user, "profile", None), "subject_id", None)
        if own_subject is None or own_subject != subject_id:
            raise HTTPException(
                status.HTTP_403_FORBIDDEN,
                "Учитель может вести темы только своего предмета.",
            )
        return
    raise HTTPException(status.HTTP_403_FORBIDDEN, "Недостаточно прав.")


@router.get("/tree", response_model=list[TopicNode])
async def get_tree(
    current_user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    subject_id: int | None = Query(None),
    quarter_id: int | None = Query(None),
):
    # Until a subject/quarter is chosen, return an empty tree rather than a 422.
    if subject_id is None or quarter_id is None:
        return []
    return await curriculum_service.get_tree(db, subject_id=subject_id, quarter_id=quarter_id)


@router.post(
    "/topics", response_model=TopicNode, status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_admin_or_teacher())],
)
async def create_topic(
    payload: TopicCreate,
    current_user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    _assert_can_edit_subject(current_user, payload.subject_id)
    t = await curriculum_service.create_topic(db, **payload.model_dump())
    # return it as a node without children (just created)
    return {
        "id": t.id, "subject_id": t.subject_id, "quarter_id": t.quarter_id,
        "parent_id": t.parent_id, "title": t.title, "note": t.note,
        "position": t.position, "materials": t.materials or [], "children": [],
    }


@router.patch(
    "/topics/{topic_id}", response_model=TopicNode,
    dependencies=[Depends(require_admin_or_teacher())],
)
async def update_topic(
    topic_id: int,
    payload: TopicUpdate,
    current_user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    t = await curriculum_service.get_topic(db, topic_id)
    if t is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Тема не найдена")
    _assert_can_edit_subject(current_user, t.subject_id)
    t = await curriculum_service.update_topic(db, t, **payload.model_dump(exclude_unset=True))
    return {
        "id": t.id, "subject_id": t.subject_id, "quarter_id": t.quarter_id,
        "parent_id": t.parent_id, "title": t.title, "note": t.note,
        "position": t.position, "materials": t.materials or [], "children": [],
    }


@router.delete(
    "/topics/{topic_id}", status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[Depends(require_admin_or_teacher())],
)
async def delete_topic(
    topic_id: int,
    current_user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    t = await curriculum_service.get_topic(db, topic_id)
    if t is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Тема не найдена")
    _assert_can_edit_subject(current_user, t.subject_id)
    await curriculum_service.delete_topic(db, t)


@router.post("/uploads/file", dependencies=[Depends(require_admin_or_teacher())])
async def upload_curriculum_file(
    current_user: CurrentUser,
    file: UploadFile = File(...),
):
    """Upload a topic attachment file to MinIO (public bucket). Returns the
    material {url, kind, filename, title} to be stored on the topic."""
    content_type = file.content_type or "application/octet-stream"
    kind = storage_service.infer_kind(content_type)
    key = storage_service.build_key("curriculum", current_user.id, file.filename)
    await storage_service.upload_fileobj(
        key=key, fileobj=file.file, content_type=content_type,
        bucket=settings.S3_PUBLIC_BUCKET,
    )
    return {
        "url": f"/api/v1/media/{key}",
        "kind": kind,
        "filename": file.filename,
        "title": file.filename,
    }