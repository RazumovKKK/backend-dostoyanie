"""Gradebook endpoints: grades, attendance, homework submissions & summaries."""

from typing import Annotated, Optional
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile, status
from fastapi.responses import JSONResponse, StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession

from datetime import date as date_cls

from app.api.deps import CurrentUser, require_admin_or_teacher
from app.core.config import settings
from app.core.roles import AdminPermission, UserRole
from app.db.session import get_db
from app.models import Lesson, Homework
from app.models.academic import PeriodType
from app.models.gradebook import AttendanceStatus, VisibilityLockLevel
from app.schemas.gradebook import (
    GradeCreate, GradeUpdate, GradeRead,
    AttendanceUpsert, AttendanceRead,
    HomeworkMaterialCreate, HomeworkMaterialRead,
    SubmissionCreate, SubmissionLinkCreate, SubmissionAttachmentRead,
    SubmissionGrade, SubmissionRead,
    HomeworkSummary, ClassStats,
    VisibilityLockUpdate, VisibilityLockRead,
    AssignmentFeedItem, TeacherStudentOverview,
)
from app.services import (
    gradebook_service, schedule_service, storage_service,
    user_service, academic_service, notification_events,
)
from sqlalchemy.orm import selectinload



router = APIRouter()


# ── helpers ─────────────────────────────────────────────────────────

def _is_admin(user) -> bool:
    return user.role in (UserRole.ADMIN, UserRole.DEPUTY_ADMIN, UserRole.SUPERADMIN)


async def _lesson_or_404(db, lesson_id: int) -> Lesson:
    lesson = await db.get(
        Lesson, lesson_id,
        options=[selectinload(Lesson.subject)],
    )
    if lesson is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Урок не найден")
    return lesson

def _assert_teacher_owns_lesson(user, lesson: Lesson):
    """A teacher may edit the gradebook only for their own lessons."""
    if user.role == UserRole.TEACHER and lesson.teacher_id != user.id:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            "Учитель может вести журнал только своих уроков.",
        )


# ── Grades ──────────────────────────────────────────────────────────

@router.post("/grades", response_model=GradeRead, status_code=status.HTTP_201_CREATED)
async def create_grade(
    payload: GradeCreate,
    current_user: Annotated["User", Depends(require_admin_or_teacher())],  # noqa: F821
    db: Annotated[AsyncSession, Depends(get_db)],
):
    lesson = await _lesson_or_404(db, payload.lesson_id)
    _assert_teacher_owns_lesson(current_user, lesson)
    g = await gradebook_service.create_grade(
        db, created_by_id=current_user.id, **payload.model_dump()
    )
    subject_name = lesson.subject.name if lesson.subject else "предмет"
    await notification_events.notify_grade_posted(
        db, student_id=g.student_id, subject_name=subject_name, value=g.value,
    )
    return g


@router.patch("/grades/{grade_id}", response_model=GradeRead)
async def update_grade(
    grade_id: int,
    payload: GradeUpdate,
    current_user: Annotated["User", Depends(require_admin_or_teacher())],  # noqa: F821
    db: Annotated[AsyncSession, Depends(get_db)],
):
    g = await gradebook_service.get_grade(db, grade_id)
    if g is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Оценка не найдена")
    lesson = await _lesson_or_404(db, g.lesson_id)
    _assert_teacher_owns_lesson(current_user, lesson)
    return await gradebook_service.update_grade(db, g, **payload.model_dump(exclude_unset=True))


@router.delete("/grades/{grade_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_grade(
    grade_id: int,
    current_user: Annotated["User", Depends(require_admin_or_teacher())],  # noqa: F821
    db: Annotated[AsyncSession, Depends(get_db)],
):
    g = await gradebook_service.get_grade(db, grade_id)
    if g is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Оценка не найдена")
    lesson = await _lesson_or_404(db, g.lesson_id)
    _assert_teacher_owns_lesson(current_user, lesson)
    await gradebook_service.delete_grade(db, g)


@router.get("/lessons/{lesson_id}/grades", response_model=list[GradeRead])
async def grades_for_lesson(
    lesson_id: int,
    current_user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    await _lesson_or_404(db, lesson_id)
    return await gradebook_service.list_grades_for_lesson(db, lesson_id)


@router.get("/students/{student_id}/grades", response_model=list[GradeRead])
async def grades_for_student(
    student_id: int,
    current_user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    # Student: only their own; parent: only their children; teacher/admin: allowed.
    if current_user.role in (UserRole.STUDENT, UserRole.NOVICE):
        if student_id != current_user.id:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Только свои оценки.")
    elif current_user.role == UserRole.PARENT:
        children = await user_service.get_children_of_parent(db, current_user.id)
        if student_id not in [c.id for c in children]:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Только оценки своих детей.")
    return await gradebook_service.list_grades_for_student(db, student_id)


# ── Attendance ──────────────────────────────────────────────────────

@router.put("/attendance", response_model=AttendanceRead)
async def upsert_attendance(
    payload: AttendanceUpsert,
    current_user: Annotated["User", Depends(require_admin_or_teacher())],  # noqa: F821
    db: Annotated[AsyncSession, Depends(get_db)],
):
    lesson = await _lesson_or_404(db, payload.lesson_id)
    _assert_teacher_owns_lesson(current_user, lesson)
    if payload.status == AttendanceStatus.ABSENT:
        subject_name = lesson.subject.name if lesson.subject else "урок"
        await notification_events.notify_absence(
            db, student_id=payload.student_id,
            subject_name=subject_name, on_date=lesson.lesson_date,
        )
    return await gradebook_service.upsert_attendance(
        db, created_by_id=current_user.id, **payload.model_dump()
    )


@router.delete("/attendance", status_code=status.HTTP_204_NO_CONTENT)
async def delete_attendance(
    current_user: Annotated["User", Depends(require_admin_or_teacher())],  # noqa: F821
    db: Annotated[AsyncSession, Depends(get_db)],
    lesson_id: int = Query(...),
    student_id: int = Query(...),
):
    lesson = await _lesson_or_404(db, lesson_id)
    _assert_teacher_owns_lesson(current_user, lesson)
    await gradebook_service.delete_attendance(db, lesson_id, student_id)


@router.get("/lessons/{lesson_id}/attendance", response_model=list[AttendanceRead])
async def attendance_for_lesson(
    lesson_id: int,
    current_user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    await _lesson_or_404(db, lesson_id)
    return await gradebook_service.list_attendance_for_lesson(db, lesson_id)


# ── Homework materials ──────────────────────────────────────────────

@router.post("/homework/{homework_id}/materials", response_model=HomeworkMaterialRead, status_code=201)
async def add_material(
    homework_id: int,
    payload: HomeworkMaterialCreate,
    current_user: Annotated["User", Depends(require_admin_or_teacher())],  # noqa: F821
    db: Annotated[AsyncSession, Depends(get_db)],
):
    hw = await db.get(Homework, homework_id)
    if hw is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "ДЗ не найдено")
    lesson = await _lesson_or_404(db, hw.lesson_id)
    _assert_teacher_owns_lesson(current_user, lesson)
    return await gradebook_service.add_material(db, homework_id=homework_id, **payload.model_dump())


@router.post(
    "/homework/{homework_id}/materials/upload",
    response_model=HomeworkMaterialRead, status_code=201,
)
async def upload_material(
    homework_id: int,
    current_user: Annotated["User", Depends(require_admin_or_teacher())],  # noqa: F821
    db: Annotated[AsyncSession, Depends(get_db)],
    file: UploadFile = File(...),
    title: str = Query(...),
):
    hw = await db.get(Homework, homework_id)
    if hw is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "ДЗ не найдено")
    lesson = await _lesson_or_404(db, hw.lesson_id)
    _assert_teacher_owns_lesson(current_user, lesson)

    size = getattr(file, "size", None)
    if size is not None and size > settings.S3_MAX_UPLOAD_MB * 1024 * 1024:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, f"Файл больше {settings.S3_MAX_UPLOAD_MB} МБ")

    content_type = file.content_type or "application/octet-stream"
    kind = storage_service.infer_kind(content_type)
    key = storage_service.build_key("materials", homework_id, file.filename)
    await storage_service.upload_fileobj(key=key, fileobj=file.file, content_type=content_type)

    return await gradebook_service.add_material_upload(
        db, homework_id=homework_id, title=title, kind=kind,
        storage_key=key, filename=file.filename or "", content_type=content_type,
        size_bytes=size or 0,
    )


@router.get("/homework/{homework_id}/materials", response_model=list[HomeworkMaterialRead])
async def list_materials(
    homework_id: int,
    current_user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    return await gradebook_service.list_materials(db, homework_id)


@router.delete("/materials/{material_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_material(
    material_id: int,
    current_user: Annotated["User", Depends(require_admin_or_teacher())],  # noqa: F821
    db: Annotated[AsyncSession, Depends(get_db)],
):
    ok = await gradebook_service.delete_material(db, material_id)
    if not ok:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Материал не найден")


# ── Homework submissions ────────────────────────────────────────────

@router.post("/submissions", response_model=SubmissionRead, status_code=201)
async def submit_homework(
    payload: SubmissionCreate,
    current_user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    # Only a student/novice can submit, and only for themselves.
    if current_user.role not in (UserRole.STUDENT, UserRole.NOVICE):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Сдавать работу может только ученик.")

    hw = await db.get(Homework, payload.homework_id)
    if hw is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Задание не найдено")
    lesson = await _lesson_or_404(db, hw.lesson_id)

    profile = current_user.profile
    if profile is None or profile.class_group_id != lesson.group_id:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Это задание не для вашего класса.")

    # Submitting/resubmitting is not allowed after the deadline.
    if hw.due_date is not None and hw.due_date < date_cls.today():
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Срок сдачи прошёл — работу сдать нельзя.")

    lock = await gradebook_service.get_visibility_lock(db, current_user.id)
    if lock is not None and lock.level != VisibilityLockLevel.NONE:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Сдача работ для вас ограничена.")

    sub = await gradebook_service.submit_homework(
        db, homework_id=payload.homework_id, student_id=current_user.id, comment=payload.comment,
    )
    await notification_events.notify_submission_received(
        db, teacher_id=lesson.teacher_id, student_name=profile.full_name,
        subject_name=lesson.subject.name if lesson.subject else "предмет",
        category=hw.category,
    )
    return sub


async def _assert_can_annotate_submission(current_user, db, submission_id: int):
    """
    Owning student, the lesson's teacher, or admin may attach files to a
    submission — the student attaches their own work, the teacher attaches
    review notes (incl. voice feedback) onto the same submission.
    """
    sub = await gradebook_service.get_submission(db, submission_id)
    if sub is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Сдача не найдена")
    if sub.student_id == current_user.id or _is_admin(current_user):
        return sub
    if current_user.role == UserRole.TEACHER:
        hw = await db.get(Homework, sub.homework_id)
        lesson = await _lesson_or_404(db, hw.lesson_id)
        if lesson.teacher_id == current_user.id:
            return sub
    raise HTTPException(status.HTTP_403_FORBIDDEN, "Недостаточно прав.")


@router.post(
    "/submissions/{submission_id}/attachments/link",
    response_model=SubmissionAttachmentRead, status_code=201,
)
async def add_submission_link(
    submission_id: int,
    payload: SubmissionLinkCreate,
    current_user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    await _assert_can_annotate_submission(current_user, db, submission_id)
    return await gradebook_service.add_submission_link(
        db, submission_id=submission_id, external_url=payload.external_url,
        kind=payload.kind, uploaded_by_id=current_user.id,
    )


@router.post(
    "/submissions/{submission_id}/attachments",
    response_model=SubmissionAttachmentRead, status_code=201,
)
async def upload_submission_attachment(
    submission_id: int,
    current_user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    file: UploadFile = File(...),
):
    await _assert_can_annotate_submission(current_user, db, submission_id)

    size = getattr(file, "size", None)
    if size is not None and size > settings.S3_MAX_UPLOAD_MB * 1024 * 1024:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, f"Файл больше {settings.S3_MAX_UPLOAD_MB} МБ")

    content_type = file.content_type or "application/octet-stream"
    kind = storage_service.infer_kind(content_type)
    key = storage_service.build_key("submissions", submission_id, file.filename)
    await storage_service.upload_fileobj(key=key, fileobj=file.file, content_type=content_type)

    return await gradebook_service.add_submission_upload(
        db, submission_id=submission_id, kind=kind, storage_key=key,
        filename=file.filename or "", content_type=content_type, size_bytes=size or 0,
        uploaded_by_id=current_user.id,
    )


@router.delete("/submission-attachments/{attachment_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_submission_attachment(
    attachment_id: int,
    current_user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    att = await gradebook_service.get_submission_attachment(db, attachment_id)
    if att is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Вложение не найдено")
    if att.uploaded_by_id != current_user.id and not _is_admin(current_user):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Не ваше вложение.")
    await gradebook_service.delete_submission_attachment_row(db, att)


@router.get("/homework/{homework_id}/submissions", response_model=list[SubmissionRead])
async def submissions_for_homework(
    homework_id: int,
    current_user: Annotated["User", Depends(require_admin_or_teacher())],  # noqa: F821
    db: Annotated[AsyncSession, Depends(get_db)],
):
    hw = await db.get(Homework, homework_id)
    if hw is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "ДЗ не найдено")
    lesson = await _lesson_or_404(db, hw.lesson_id)
    _assert_teacher_owns_lesson(current_user, lesson)
    return await gradebook_service.list_submissions_for_homework(db, homework_id)


@router.patch("/submissions/{submission_id}", response_model=SubmissionRead)
async def grade_submission(
    submission_id: int,
    payload: SubmissionGrade,
    current_user: Annotated["User", Depends(require_admin_or_teacher())],  # noqa: F821
    db: Annotated[AsyncSession, Depends(get_db)],
):
    sub = await gradebook_service.get_submission(db, submission_id)
    if sub is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Сдача не найдена")
    hw = await db.get(Homework, sub.homework_id)
    lesson = await _lesson_or_404(db, hw.lesson_id)
    _assert_teacher_owns_lesson(current_user, lesson)
    result = await gradebook_service.grade_submission(
        db, sub, created_by_id=current_user.id, **payload.model_dump()
    )
    subject_name = lesson.subject.name if lesson.subject else "предмет"
    if payload.grade_value is not None:
        await notification_events.notify_grade_posted(
            db, student_id=sub.student_id, subject_name=subject_name, value=payload.grade_value,
        )
    else:
        await notification_events.notify_work_reviewed(
            db, student_id=sub.student_id, subject_name=subject_name,
            category=hw.category, status=payload.status, comment=payload.grade_comment,
        )
    return result


# ── Summary ─────────────────────────────────────────────────────────

@router.get("/homework/{homework_id}/summary", response_model=HomeworkSummary)
async def homework_summary(
    homework_id: int,
    current_user: Annotated["User", Depends(require_admin_or_teacher())],  # noqa: F821
    db: Annotated[AsyncSession, Depends(get_db)],
):
    hw = await db.get(Homework, homework_id)
    if hw is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "ДЗ не найдено")
    lesson = await _lesson_or_404(db, hw.lesson_id)
    _assert_teacher_owns_lesson(current_user, lesson)
    result = await gradebook_service.homework_summary(db, homework_id)
    return result

@router.get("/stats/class/{group_id}", response_model=ClassStats)
async def class_statistics(
    group_id: int,
    current_user: Annotated["User", Depends(require_admin_or_teacher())],  # noqa: F821
    db: Annotated[AsyncSession, Depends(get_db)],
    quarter_index: Optional[int] = Query(None, ge=1, le=4),
    range_start: Optional[date_cls] = Query(None),
    range_end: Optional[date_cls] = Query(None),
):
    """
    Class statistics. Pass range_start+range_end directly, or quarter_index -
    in which case the quarter bounds are taken from the current academic year.
    """
    rs, re = range_start, range_end

    if quarter_index is not None and (rs is None or re is None):
        year = await academic_service.get_current_year(db)
        if year is None:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "Не задан текущий учебный год.")
        q = next(
            (p for p in year.periods
             if p.kind == PeriodType.QUARTER and p.quarter_index == quarter_index),
            None,
        )
        if q is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, f"{quarter_index}-я четверть не настроена.")
        rs, re = q.starts_on, q.ends_on

    if rs is None or re is None:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            "Укажите quarter_index или range_start+range_end.",
        )

    return await gradebook_service.class_stats_for_period(
        db, group_id=group_id, range_start=rs, range_end=re,
        quarter_index=quarter_index,
    )


# ── Visibility lock ─────────────────────────────────────────────────

async def _assert_can_view_student(current_user, db, student_id: int):
    """Self, parent of that child, teacher who teaches them, or admin-tier."""
    if _is_admin(current_user) or current_user.id == student_id:
        return
    if current_user.role == UserRole.TEACHER:
        if await schedule_service.teacher_teaches_student(db, current_user.id, student_id):
            return
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Вы не ведёте уроки у этого ученика.")
    if current_user.role == UserRole.PARENT:
        children = await user_service.get_children_of_parent(db, current_user.id)
        if student_id in [c.id for c in children]:
            return
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Только про своих детей.")
    raise HTTPException(status.HTTP_403_FORBIDDEN, "Недостаточно прав.")


@router.get("/students/{student_id}/visibility-lock", response_model=VisibilityLockRead)
async def get_visibility_lock(
    student_id: int,
    current_user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    await _assert_can_view_student(current_user, db, student_id)
    lock = await gradebook_service.get_visibility_lock(db, student_id)
    if lock is None:
        return VisibilityLockRead(student_id=student_id, level=VisibilityLockLevel.NONE)
    return lock


@router.put("/students/{student_id}/visibility-lock", response_model=VisibilityLockRead)
async def set_visibility_lock(
    student_id: int,
    payload: VisibilityLockUpdate,
    current_user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    if current_user.role == UserRole.TEACHER:
        if not await schedule_service.teacher_teaches_student(db, current_user.id, student_id):
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Вы не ведёте уроки у этого ученика.")
    elif current_user.role == UserRole.SUPERADMIN:
        pass
    elif current_user.role in (UserRole.ADMIN, UserRole.DEPUTY_ADMIN):
        perms = await user_service.get_user_permissions(db, current_user)
        if AdminPermission.MANAGE_HOMEWORK_LOCKS not in perms:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Missing permission: manage_homework_locks")
    else:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Недостаточно прав.")

    return await gradebook_service.set_visibility_lock(
        db, student_id=student_id, level=payload.level,
        reason=payload.reason, set_by_id=current_user.id,
    )


# ── Diary feed ───────────────────────────────────────────────────────

@router.get("/assignments", response_model=list[AssignmentFeedItem])
async def list_assignments(
    current_user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    student_id: Optional[int] = Query(None),
    category: Optional[str] = Query(None),
    subject_id: Optional[int] = Query(None),
    sort: str = Query("date"),
):
    target_id = student_id or current_user.id
    await _assert_can_view_student(current_user, db, target_id)

    # The lock applies only to the student; parent/teacher/admin can always see it.
    if current_user.id == target_id:
        lock = await gradebook_service.get_visibility_lock(db, target_id)
        if lock is not None and lock.level == VisibilityLockLevel.FULL:
            return JSONResponse(
                status_code=status.HTTP_403_FORBIDDEN,
                content={"detail": "homework_locked", "level": "full"},
            )

    return await gradebook_service.list_assignments(
        db, student_id=target_id, category=category, subject_id=subject_id, sort=sort,
    )


@router.get("/teacher/students", response_model=list[TeacherStudentOverview])
async def teacher_students_overview(
    current_user: Annotated["User", Depends(require_admin_or_teacher())],  # noqa: F821
    db: Annotated[AsyncSession, Depends(get_db)],
    group_id: int = Query(...),
    category: Optional[str] = Query(None),
    search: Optional[str] = Query(None),
):
    teacher_id = None if _is_admin(current_user) else current_user.id
    return await gradebook_service.list_group_students_overview(
        db, group_id=group_id, teacher_id=teacher_id, category=category, search=search,
    )


@router.get("/teacher/students/{student_id}/assignments", response_model=list[AssignmentFeedItem])
async def teacher_student_assignments(
    student_id: int,
    current_user: Annotated["User", Depends(require_admin_or_teacher())],  # noqa: F821
    db: Annotated[AsyncSession, Depends(get_db)],
    category: Optional[str] = Query(None),
    subject_id: Optional[int] = Query(None),
    sort: str = Query("date"),
):
    await _assert_can_view_student(current_user, db, student_id)
    teacher_id = None if _is_admin(current_user) else current_user.id
    return await gradebook_service.list_assignments(
        db, student_id=student_id, category=category, subject_id=subject_id,
        teacher_id=teacher_id, sort=sort,
    )


# ── File downloads (proxy-streamed from MinIO, permission-checked) ────

def _content_disposition(filename: Optional[str], disposition: str = "inline") -> str:
    """
    Build an HTTP-safe Content-Disposition header.
    File names may contain Cyrillic, while headers allow only latin-1, so we
    provide an ASCII fallback (filename=) plus the full UTF-8 name per RFC 5987
    (filename*=). Otherwise StreamingResponse fails with UnicodeEncodeError.
    """
    name = filename or "file"
    ascii_name = name.encode("ascii", "ignore").decode("ascii") or "file"
    return f"{disposition}; filename=\"{ascii_name}\"; filename*=UTF-8''{quote(name)}"


async def _stream_key(storage_key: Optional[str], filename: Optional[str]):
    if not storage_key:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Файл не найден")
    try:
        chunks, content_type, _length = await storage_service.stream_object(storage_key)
    except FileNotFoundError:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Файл не найден")
    headers = {"Content-Disposition": _content_disposition(filename)}
    return StreamingResponse(chunks, media_type=content_type or "application/octet-stream", headers=headers)


async def _class_group_ids_for_user(current_user, db) -> set[int]:
    """Class groups this user may see materials for (student: own class; parent: children's classes)."""
    if current_user.role in (UserRole.STUDENT, UserRole.NOVICE):
        profile = current_user.profile
        return {profile.class_group_id} if profile and profile.class_group_id else set()
    if current_user.role == UserRole.PARENT:
        children = await user_service.get_children_of_parent(db, current_user.id)
        return {c.profile.class_group_id for c in children if c.profile and c.profile.class_group_id}
    return set()


@router.get("/files/materials/{material_id}")
async def download_material(
    material_id: int,
    current_user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    from app.models import HomeworkMaterial

    material = await db.get(HomeworkMaterial, material_id)
    if material is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Материал не найден")
    hw = await db.get(Homework, material.homework_id)
    lesson = await _lesson_or_404(db, hw.lesson_id)

    allowed = (
        _is_admin(current_user)
        or lesson.teacher_id == current_user.id
        or lesson.group_id in await _class_group_ids_for_user(current_user, db)
    )
    if not allowed:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Недостаточно прав.")

    return await _stream_key(material.storage_key, material.filename)


@router.get("/files/submission-attachments/{attachment_id}")
async def download_submission_attachment(
    attachment_id: int,
    current_user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    att = await gradebook_service.get_submission_attachment(db, attachment_id)
    if att is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Вложение не найдено")
    sub = await gradebook_service.get_submission(db, att.submission_id)
    hw = await db.get(Homework, sub.homework_id)
    lesson = await _lesson_or_404(db, hw.lesson_id)

    allowed = (
        _is_admin(current_user)
        or lesson.teacher_id == current_user.id
        or sub.student_id == current_user.id
    )
    if not allowed and current_user.role == UserRole.PARENT:
        children = await user_service.get_children_of_parent(db, current_user.id)
        allowed = sub.student_id in [c.id for c in children]
    if not allowed:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Недостаточно прав.")

    return await _stream_key(att.storage_key, att.filename)