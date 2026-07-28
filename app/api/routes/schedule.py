"""Schedule endpoints — read views for everyone, admin-only mutations."""

from datetime import date as date_cls
from typing import Annotated, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession
from fastapi import Body
from app.schemas.schedule import ClassGroupUpdate
from app.schemas.user import UserRead
from app.services import schedule_service, user_service, academic_service, notification_events
from fastapi import Body
from fastapi.responses import JSONResponse
from app.schemas.schedule import ClassGroupUpdate
from app.schemas.user import UserRead
from app.api.deps import CurrentUser, require_admin_tier
from app.core.roles import UserRole
from app.db.session import get_db
from app.schemas.schedule import (
    ClassGroupCreate,
    ClassGroupRead,
    GenerateLessonsRequest,
    GenerateLessonsResult,
    HomeworkCreate,
    HomeworkRead,
    LessonCreate,
    LessonRead,
    LessonUpdate,
    ScheduleTemplateCreate,
    ScheduleTemplateRead,
    SubjectCreate,
    SubjectRead,
    TimePeriodCreate,
    TimePeriodRead,
    WeekScheduleResponse,
    LessonDeleteScope,
    RecurringLessonCreate,
    RecurringLessonResult,
)
from app.services import schedule_service
from fastapi.responses import JSONResponse
from app.schemas.schedule import (
    RecurringLessonCreate,
    RecurringLessonResult,
    LessonDeleteScope,
)
from typing import Annotated

from fastapi import Depends, HTTPException, Query, status
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import require_admin_tier
from app.db.session import get_db
from app.schemas.schedule import (
    LessonDeleteScope,
    RecurringLessonCreate,
    RecurringLessonResult,
)
from app.services import schedule_service
from app.api.deps import require_admin_or_teacher
router = APIRouter()


# ──────────────────────────────────────────────────────────────────────
#  Catalogs — listing is open to authenticated users; writes admin-only
# ──────────────────────────────────────────────────────────────────────

@router.get("/subjects", response_model=list[SubjectRead])
async def list_subjects(
    current_user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    include_inactive: bool = False,
):
    return await schedule_service.list_subjects(db, include_inactive=include_inactive)


@router.post(
    "/subjects",
    response_model=SubjectRead,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_admin_tier())],
)
async def create_subject(
    payload: SubjectCreate,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    from app.models import Subject
    subj = Subject(**payload.model_dump())
    db.add(subj)
    await db.commit()
    await db.refresh(subj)
    return subj


@router.get("/groups", response_model=list[ClassGroupRead])
async def list_groups(
    current_user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    academic_year: Optional[str] = None,
):
    return await schedule_service.list_class_groups(db, academic_year=academic_year)


@router.post(
    "/groups",
    response_model=ClassGroupRead,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_admin_tier())],
)
async def create_group(
    payload: ClassGroupCreate,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    from app.models import ClassGroup
    grp = ClassGroup(**payload.model_dump())
    db.add(grp)
    await db.commit()
    await db.refresh(grp)
    return grp


@router.get("/periods", response_model=list[TimePeriodRead])
async def list_periods(
    current_user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    return await schedule_service.list_time_periods(db)


@router.post(
    "/periods",
    response_model=TimePeriodRead,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_admin_tier())],
)
async def create_period(
    payload: TimePeriodCreate,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    from app.models import TimePeriod
    p = TimePeriod(**payload.model_dump())
    db.add(p)
    await db.commit()
    await db.refresh(p)
    return p


# ──────────────────────────────────────────────────────────────────────
#  Templates (admin only)
# ──────────────────────────────────────────────────────────────────────

@router.post(
    "/templates",
    response_model=ScheduleTemplateRead,
    status_code=status.HTTP_201_CREATED,
)
async def create_template(
    payload: ScheduleTemplateCreate,
    current_user: Annotated["User", Depends(require_admin_tier())],  # noqa: F821
    db: Annotated[AsyncSession, Depends(get_db)],
):
    try:
        tpl = await schedule_service.create_template(
            db, created_by_id=current_user.id, **payload.model_dump()
        )
    except ValueError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc))
    return tpl


@router.get("/templates", response_model=list[ScheduleTemplateRead])
async def list_templates(
    current_user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    group_id: int = Query(..., description="filter by class group"),
    on_date: Optional[date_cls] = None,
):
    return await schedule_service.list_templates_for_group(
        db, group_id=group_id, on_date=on_date
    )


@router.post(
    "/templates/generate",
    response_model=GenerateLessonsResult,
)
async def generate_lessons(
    payload: GenerateLessonsRequest,
    current_user: Annotated["User", Depends(require_admin_tier())],  # noqa: F821
    db: Annotated[AsyncSession, Depends(get_db)],
):
    try:
        created, skipped = await schedule_service.generate_lessons_from_templates(
            db,
            range_start=payload.range_start,
            range_end=payload.range_end,
            created_by_id=current_user.id,
            group_id=payload.group_id,
            overwrite_existing=payload.overwrite_existing,
        )
    except ValueError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc))
    return GenerateLessonsResult(
        created=created,
        skipped=skipped,
        range_start=payload.range_start,
        range_end=payload.range_end,
    )


# ──────────────────────────────────────────────────────────────────────
#  Week view — the main read endpoint for the frontend grid
# ──────────────────────────────────────────────────────────────────────

@router.get("/week", response_model=WeekScheduleResponse)
async def get_week(
    current_user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    anchor: date_cls = Query(..., description="any date inside the desired week"),
    group_id: Optional[int] = None,
    teacher_id: Optional[int] = None,
    include_assignments: bool = Query(False),
):
    """
    Returns lessons for the ISO week containing `anchor`, plus the period
    rows so the frontend can render the grid in one round-trip.

    Authorization:
      * students/novices → can only request their own group (auto-resolved if
        neither group_id nor teacher_id is provided)
      * teachers → can request their own teacher_id, or any group
      * admins → unrestricted
    """
    range_start, range_end = schedule_service.week_bounds(anchor)
    return await _build_range_view(
        db, current_user, range_start, range_end, group_id, teacher_id, include_assignments
    )


@router.get("/day", response_model=WeekScheduleResponse)
async def get_day(
    current_user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    on_date: date_cls = Query(...),
    group_id: Optional[int] = None,
    teacher_id: Optional[int] = None,
):
    return await _build_range_view(
        db, current_user, on_date, on_date, group_id, teacher_id
    )


@router.get("/month", response_model=WeekScheduleResponse)
async def get_month(
    current_user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    anchor: date_cls = Query(..., description="any date inside the desired month"),
    group_id: Optional[int] = None,
    teacher_id: Optional[int] = None,
):
    range_start, range_end = schedule_service.month_bounds(anchor)
    return await _build_range_view(
        db, current_user, range_start, range_end, group_id, teacher_id
    )


async def _build_range_view(
    db: AsyncSession,
    current_user,
    range_start: date_cls,
    range_end: date_cls,
    group_id: Optional[int],
    teacher_id: Optional[int],
    include_assignments: bool = False,
) -> WeekScheduleResponse:
    # Auto-resolve scope based on role if caller didn't specify.
    if group_id is None and teacher_id is None:
        if current_user.role in (UserRole.STUDENT, UserRole.NOVICE):
            group_id = await schedule_service.resolve_user_group_id(db, current_user)
            if group_id is None:
                raise HTTPException(
                    status.HTTP_400_BAD_REQUEST,
                    "У вас не назначен класс — попросите администратора назначить его.",
                )
        elif current_user.role == UserRole.TEACHER:
            teacher_id = current_user.id
        else:
            # Parents (and anyone else) must explicitly choose a child's group.
            raise HTTPException(
                status.HTTP_400_BAD_REQUEST,
                "Provide group_id or teacher_id.",
            )

    # Authorization: non-admins can only read their own scope.
    is_admin = current_user.role in (
        UserRole.ADMIN, UserRole.DEPUTY_ADMIN, UserRole.SUPERADMIN
    )
    if not is_admin:
        if current_user.role in (UserRole.STUDENT, UserRole.NOVICE):
            own_group = await schedule_service.resolve_user_group_id(db, current_user)
            if group_id != own_group or teacher_id is not None:
                raise HTTPException(
                    status.HTTP_403_FORBIDDEN, "You can only view your own schedule."
                )
        elif current_user.role == UserRole.TEACHER:
            # Teachers may see any group's schedule (legitimate need) but if
            # filtering by teacher_id, it must be themselves.
            if teacher_id is not None and teacher_id != current_user.id:
                raise HTTPException(
                    status.HTTP_403_FORBIDDEN,
                    "Teachers can only view their own teacher schedule.",
                )
        elif current_user.role == UserRole.PARENT:
            # Parents may only view the class of one of their linked children.
            children = await user_service.get_children_of_parent(db, current_user.id)
            child_group_ids = {
                c.profile.class_group_id
                for c in children
                if c.profile is not None and c.profile.class_group_id is not None
            }
            if teacher_id is not None or group_id not in child_group_ids:
                raise HTTPException(
                    status.HTTP_403_FORBIDDEN,
                    "Родитель может смотреть только расписание своих детей.",
                )
        else:
            # Unknown non-admin role → deny by default.
            raise HTTPException(
                status.HTTP_403_FORBIDDEN, "Not allowed to view this schedule."
            )

    periods = await schedule_service.list_time_periods(db)
    lessons = await schedule_service.get_lessons_in_range(
        db,
        range_start=range_start,
        range_end=range_end,
        group_id=group_id,
        teacher_id=teacher_id,
        include_assignments=include_assignments,
    )

    non_working = await academic_service.non_working_days_in_range(
        db, range_start, range_end
    )

    return WeekScheduleResponse(
        range_start=range_start,
        range_end=range_end,
        periods=periods,
        lessons=lessons,
        non_working_days=non_working,
    )
# ──────────────────────────────────────────────────────────────────────
#  Per-lesson endpoints (admin/teacher write, anyone in scope can read)
# ──────────────────────────────────────────────────────────────────────

@router.post(
    "/lessons",
    response_model=LessonRead,
    status_code=status.HTTP_201_CREATED,
)
async def create_lesson(
    payload: LessonCreate,
    current_user: Annotated["User", Depends(require_admin_or_teacher())],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    data = payload.model_dump()
    # A teacher can only create a lesson with themselves as the teacher.
    if current_user.role == UserRole.TEACHER:
        data["teacher_id"] = current_user.id
    try:
        lesson = await schedule_service.create_ad_hoc_lesson(
            db, created_by_id=current_user.id, **data
        )
    except ValueError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc))
    full = await schedule_service.get_lesson(db, lesson.id)
    # notify the class and parents about the new lesson (failures do not block the response)
    try:
        await notification_events.notify_lesson_added(
            db,
            group_id=full.group_id,
            subject_name=full.subject.name if full.subject else "предмет",
            on_date=full.lesson_date,
        )
    except Exception:  # noqa: BLE001
        pass
    return full


@router.patch("/lessons/{lesson_id}", response_model=LessonRead)
async def update_lesson(
    lesson_id: int,
    payload: LessonUpdate,
    current_user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    lesson = await schedule_service.get_lesson(db, lesson_id)
    if lesson is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Lesson not found")

    is_admin = current_user.role in (
        UserRole.ADMIN, UserRole.DEPUTY_ADMIN, UserRole.SUPERADMIN
    )
    is_assigned_teacher = (
        current_user.role == UserRole.TEACHER and lesson.teacher_id == current_user.id
    )
    if not (is_admin or is_assigned_teacher):
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            "Only admins or the assigned teacher can edit this lesson.",
        )

    # Teachers may change subject/room/topic/timing of their own lesson,
    # but cannot reassign it to a different teacher.
    if is_assigned_teacher and not is_admin:
        forbidden = {"teacher_id", "period_id"}
        sent = {k for k, v in payload.model_dump(exclude_unset=True).items() if v is not None}
        if sent & forbidden:
            raise HTTPException(
                status.HTTP_403_FORBIDDEN,
                "Teachers cannot reassign the teacher or period of a lesson.",
            )

    try:
        lesson = await schedule_service.update_lesson(
            db, lesson, **payload.model_dump(exclude_unset=True)
        )
    except ValueError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc))
    return await schedule_service.get_lesson(db, lesson.id)


# ──────────────────────────────────────────────────────────────────────
#  Homework
# ──────────────────────────────────────────────────────────────────────

@router.put(
    "/lessons/{lesson_id}/homework",
    response_model=HomeworkRead,
)
async def set_homework(
    lesson_id: int,
    payload: HomeworkCreate,
    current_user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    lesson = await schedule_service.get_lesson(db, lesson_id)
    if lesson is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Lesson not found")

    is_admin = current_user.role in (
        UserRole.ADMIN, UserRole.DEPUTY_ADMIN, UserRole.SUPERADMIN
    )
    is_assigned_teacher = (
        current_user.role == UserRole.TEACHER and lesson.teacher_id == current_user.id
    )
    if not (is_admin or is_assigned_teacher):
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            "Only admins or the assigned teacher can manage homework.",
        )

    return await schedule_service.upsert_homework(
        db,
        lesson=lesson,
        description=payload.description,
        due_date=payload.due_date,
        attachment_url=payload.attachment_url,
    )


@router.delete(
    "/lessons/{lesson_id}/homework",
    status_code=status.HTTP_204_NO_CONTENT,
)
async def delete_homework(
    lesson_id: int,
    current_user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    lesson = await schedule_service.get_lesson(db, lesson_id)
    if lesson is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Lesson not found")

    is_admin = current_user.role in (
        UserRole.ADMIN, UserRole.DEPUTY_ADMIN, UserRole.SUPERADMIN
    )
    is_assigned_teacher = (
        current_user.role == UserRole.TEACHER and lesson.teacher_id == current_user.id
    )
    if not (is_admin or is_assigned_teacher):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Not allowed")

    await schedule_service.delete_homework(db, lesson)


@router.put(
    "/lessons/{lesson_id}/classwork",
    response_model=HomeworkRead,
)
async def set_classwork(
    lesson_id: int,
    payload: HomeworkCreate,
    current_user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    lesson = await schedule_service.get_lesson(db, lesson_id)
    if lesson is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Lesson not found")

    is_admin = current_user.role in (
        UserRole.ADMIN, UserRole.DEPUTY_ADMIN, UserRole.SUPERADMIN
    )
    is_assigned_teacher = (
        current_user.role == UserRole.TEACHER and lesson.teacher_id == current_user.id
    )
    if not (is_admin or is_assigned_teacher):
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            "Only admins or the assigned teacher can manage classwork.",
        )

    return await schedule_service.upsert_classwork(
        db,
        lesson=lesson,
        description=payload.description,
        due_date=payload.due_date,
        attachment_url=payload.attachment_url,
    )


@router.delete(
    "/lessons/{lesson_id}/classwork",
    status_code=status.HTTP_204_NO_CONTENT,
)
async def delete_classwork(
    lesson_id: int,
    current_user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    lesson = await schedule_service.get_lesson(db, lesson_id)
    if lesson is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Lesson not found")

    is_admin = current_user.role in (
        UserRole.ADMIN, UserRole.DEPUTY_ADMIN, UserRole.SUPERADMIN
    )
    is_assigned_teacher = (
        current_user.role == UserRole.TEACHER and lesson.teacher_id == current_user.id
    )
    if not (is_admin or is_assigned_teacher):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Not allowed")

    await schedule_service.delete_classwork(db, lesson)


@router.post(  # noqa: F821
    "/lessons/recurring",
    response_model=RecurringLessonResult,
    status_code=status.HTTP_201_CREATED,
    responses={
        409: {
            "description": "One or more target windows already booked",
            "content": {
                "application/json": {
                    "example": {
                        "detail": "recurring_conflict",
                        "busy_dates": ["2026-06-15", "2026-06-29"],
                        "total_occurrences": 8,
                    }
                }
            },
        }
    },
)
async def create_recurring_lesson(
    payload: RecurringLessonCreate,
    current_user: Annotated["User", Depends(require_admin_or_teacher())],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    # A teacher can only create a series for themselves.
    teacher_id = (
        current_user.id
        if current_user.role == UserRole.TEACHER
        else payload.teacher_id
    )
    try:
        series, occ_dates, overwritten = await schedule_service.create_lesson_series(
            db,
            created_by_id=current_user.id,
            group_id=payload.group_id,
            subject_id=payload.subject_id,
            teacher_id=teacher_id,            #
            lesson_date=payload.lesson_date,
            until_date=payload.until_date,
            starts_at=payload.starts_at,
            ends_at=payload.ends_at,
            interval_weeks=payload.interval_weeks,
            room=payload.room,
            topic=payload.topic,
            overwrite_existing=payload.overwrite_existing,
        )
    except ValueError as exc:
        busy = getattr(exc, "busy_dates", None)
        if busy is not None:
            return JSONResponse(
                status_code=status.HTTP_409_CONFLICT,
                content={
                    "detail": "recurring_conflict",
                    "busy_dates": [d.isoformat() for d in busy],
                    "total_occurrences": getattr(exc, "total_occurrences", len(busy)),
                },
            )
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc))

    # notify the class and parents about the new lessons in the series (when count>1 the
    # subject name is not used in the text, so it is not fetched)
    if occ_dates:
        try:
            await notification_events.notify_lesson_added(
                db,
                group_id=payload.group_id,
                subject_name="предмет",
                on_date=min(occ_dates),
                count=len(occ_dates),
            )
        except Exception:  # noqa: BLE001
            pass

    return RecurringLessonResult(
        series_id=series.id,
        created=len(occ_dates),
        overwritten=overwritten,
        occurrence_dates=occ_dates,
    )


@router.delete("/lessons/{lesson_id}", status_code=status.HTTP_200_OK)  # noqa: F821
async def delete_lesson(
    lesson_id: int,
    current_user: Annotated["User", Depends(require_admin_or_teacher())],
    db: Annotated[AsyncSession, Depends(get_db)],
    scope: LessonDeleteScope = Query(
        LessonDeleteScope.THIS,
        description="this=only this; future=this+later in series; all=whole series",
    ),
):
    lesson = await schedule_service.get_lesson(db, lesson_id)
    if lesson is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Lesson not found")

    # A teacher can only delete their own lessons.
    if current_user.role == UserRole.TEACHER and lesson.teacher_id != current_user.id:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            "Teachers can only delete their own lessons.",
        )

    deleted = await schedule_service.delete_lesson_scoped(
        db, lesson=lesson, scope=scope.value
    )
    return {"deleted": deleted, "scope": scope.value}

@router.get(
    "/groups/{group_id}/students",
    response_model=list[UserRead],
    dependencies=[Depends(require_admin_or_teacher())],
)
async def list_group_students(
    group_id: int,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    group = await schedule_service.get_class_group(db, group_id)
    if group is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Класс не найден")
    students = await schedule_service.get_group_students(db, group_id)
    return [UserRead.model_validate(u) for u in students]


@router.get(
    "/groups/{group_id}/lessons/count",
    dependencies=[Depends(require_admin_tier())],
)
async def count_group_lessons_endpoint(
    group_id: int,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    group = await schedule_service.get_class_group(db, group_id)
    if group is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Класс не найден")
    count = await schedule_service.count_group_lessons(db, group_id)
    return {"group_id": group_id, "lessons": count}


@router.patch(
    "/groups/{group_id}",
    response_model=ClassGroupRead,
    dependencies=[Depends(require_admin_tier())],
)
async def update_group(
    group_id: int,
    payload: ClassGroupUpdate,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    group = await schedule_service.get_class_group(db, group_id)
    if group is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Класс не найден")
    try:
        group = await schedule_service.update_class_group(
            db, group, **payload.model_dump(exclude_unset=True)
        )
    except ValueError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc))
    return group


@router.post(
    "/groups/{group_id}/reassign-lessons",
    dependencies=[Depends(require_admin_tier())],
)
async def reassign_group_lessons_endpoint(
    group_id: int,
    db: Annotated[AsyncSession, Depends(get_db)],
    target_group_id: int = Body(..., embed=True),
):
    """Move all lessons from `group_id` to `target_group_id`.
    Lessons that would collide in the target are left in place and reported."""
    source = await schedule_service.get_class_group(db, group_id)
    if source is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Класс не найден")
    target = await schedule_service.get_class_group(db, target_group_id)
    if target is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Целевой класс не найден")
    if target_group_id == group_id:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST, "Нельзя переносить в тот же класс"
        )
    moved, conflicts = await schedule_service.reassign_group_lessons(
        db, source_group_id=group_id, target_group_id=target_group_id
    )
    return {"moved": moved, "conflicts": conflicts, "conflict_count": len(conflicts)}


@router.delete(
    "/groups/{group_id}/lessons",
    dependencies=[Depends(require_admin_tier())],
)
async def delete_group_lessons_endpoint(
    group_id: int,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    group = await schedule_service.get_class_group(db, group_id)
    if group is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Класс не найден")
    deleted = await schedule_service.delete_group_lessons(db, group_id)
    return {"deleted": deleted}


@router.delete(
    "/groups/{group_id}",
    dependencies=[Depends(require_admin_tier())],
    responses={
        409: {
            "description": "Group still has students or lessons",
            "content": {
                "application/json": {
                    "example": {
                        "detail": "group_not_empty",
                        "students": 12,
                        "lessons": 40,
                    }
                }
            },
        }
    },
)
async def delete_group(
    group_id: int,
    db: Annotated[AsyncSession, Depends(get_db)],
    force: bool = Query(
        False,
        description="If true, detach remaining students and delete remaining "
        "lessons before removing the group.",
    ),
):
    group = await schedule_service.get_class_group(db, group_id)
    if group is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Класс не найден")
    try:
        await schedule_service.delete_class_group(db, group, force=force)
    except ValueError as exc:
        # Non-empty group without force → structured 409 the frontend reads.
        students = getattr(exc, "students", None)
        lessons = getattr(exc, "lessons", None)
        if students is not None or lessons is not None:
            return JSONResponse(
                status_code=status.HTTP_409_CONFLICT,
                content={
                    "detail": "group_not_empty",
                    "students": students or 0,
                    "lessons": lessons or 0,
                },
            )
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc))
    return JSONResponse(status_code=status.HTTP_200_OK, content={"deleted": True})


@router.delete(
    "/subjects/{subject_id}",
    dependencies=[Depends(require_admin_tier())],
    responses={
        409: {
            "description": "Subject still has lessons",
            "content": {
                "application/json": {
                    "example": {"detail": "subject_in_use", "lessons": 12}
                }
            },
        }
    },
)
async def delete_subject(
    subject_id: int,
    db: Annotated[AsyncSession, Depends(get_db)],
    force: bool = Query(False, description="Скрыть предмет несмотря на наличие уроков."),
    delete_lessons: bool = Query(False, description="Также удалить уроки и серии этого предмета."),
):
    result = await schedule_service.delete_subject(
        db, subject_id, force=force, delete_lessons=delete_lessons
    )
    if result is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Предмет не найден")
    if isinstance(result, dict):
        return JSONResponse(status_code=status.HTTP_409_CONFLICT, content=result)
    return JSONResponse(status_code=status.HTTP_200_OK, content={"deleted": True})
