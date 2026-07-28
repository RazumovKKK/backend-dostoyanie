"""Schedule domain service: CRUD + week-view query + template materialization."""

from datetime import date, time, timedelta
from typing import Optional
from sqlalchemy import and_, delete, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload
from sqlalchemy import delete as sa_delete
from app.models import (ClassGroup, Homework, Lesson, LessonSeries,
                        Profile, ScheduleTemplate, Subject, TimePeriod, User,
                        WorkCategory)
from sqlalchemy import func
from datetime import date, time, timedelta
from typing import Optional

from sqlalchemy import delete, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Lesson, LessonSeries, TimePeriod

# ──────────────────────────────────────────────────────────────────────
#  Catalog CRUD — Subject, ClassGroup, TimePeriod
#  (small wrappers; admin endpoints call these)
# ──────────────────────────────────────────────────────────────────────

async def list_subjects(db: AsyncSession, *, include_inactive: bool = False):
    stmt = select(Subject).order_by(Subject.name)
    if not include_inactive:
        stmt = stmt.where(Subject.is_active.is_(True))
    return list((await db.execute(stmt)).scalars().all())


async def list_class_groups(db: AsyncSession, *, academic_year: Optional[str] = None):
    stmt = select(ClassGroup).order_by(ClassGroup.academic_year.desc(), ClassGroup.name)
    if academic_year:
        stmt = stmt.where(ClassGroup.academic_year == academic_year)
    return list((await db.execute(stmt)).scalars().all())


async def list_time_periods(db: AsyncSession):
    stmt = select(TimePeriod).order_by(TimePeriod.order_index)
    return list((await db.execute(stmt)).scalars().all())


# ──────────────────────────────────────────────────────────────────────
#  Schedule templates
# ──────────────────────────────────────────────────────────────────────

async def list_templates_for_group(
    db: AsyncSession, group_id: int, on_date: Optional[date] = None
):
    """All templates valid for a group, optionally only those covering `on_date`."""
    stmt = select(ScheduleTemplate).where(ScheduleTemplate.group_id == group_id)
    if on_date is not None:
        stmt = stmt.where(
            and_(
                ScheduleTemplate.valid_from <= on_date,
                (ScheduleTemplate.valid_to.is_(None))
                | (ScheduleTemplate.valid_to >= on_date),
            )
        )
    return list((await db.execute(stmt)).scalars().all())


async def create_template(
    db: AsyncSession, *, created_by_id: int, **fields
) -> ScheduleTemplate:
    tpl = ScheduleTemplate(created_by_id=created_by_id, **fields)
    db.add(tpl)
    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise ValueError(f"Template conflicts with existing slot: {exc.orig}") from exc
    await db.refresh(tpl)
    return tpl


# ──────────────────────────────────────────────────────────────────────
#  Week / day / month view — the main read query
# ──────────────────────────────────────────────────────────────────────

async def get_lessons_in_range(
    db: AsyncSession,
    *,
    range_start: date,
    range_end: date,
    group_id: Optional[int] = None,
    teacher_id: Optional[int] = None,
    include_assignments: bool = False,
) -> list[Lesson]:
    """
    Core query for the schedule grid. Filters by date range and EITHER
    group (student view) OR teacher (teacher view).

    Eagerly loads subject, period, homework, and the teacher's profile so
    the response can include the teacher's display name without a second
    query per row.
    """
    stmt = (
        select(Lesson)
        .where(
            Lesson.lesson_date >= range_start,
            Lesson.lesson_date <= range_end,
        )
        .options(
            selectinload(Lesson.subject),
            selectinload(Lesson.period),
            selectinload(Lesson.assignments),
        )
        .order_by(Lesson.lesson_date, Lesson.period_id)
    )
    if group_id is not None:
        stmt = stmt.where(Lesson.group_id == group_id)
    if teacher_id is not None:
        stmt = stmt.where(Lesson.teacher_id == teacher_id)
    if not include_assignments:
        # placeholder lessons for subject assignments are not shown in the schedule
        stmt = stmt.where(Lesson.is_assignment.isnot(True))

    lessons = list((await db.execute(stmt)).scalars().all())

    # Attach teacher display names in one extra query (avoids N+1).
    teacher_ids = {l.teacher_id for l in lessons}
    if teacher_ids:
        name_rows = await db.execute(
            select(Profile.user_id, Profile.full_name).where(
                Profile.user_id.in_(teacher_ids)
            )
        )
        names = {uid: name for uid, name in name_rows.all()}
        for l in lessons:
            # stash on the ORM instance; LessonRead reads it via from_attributes
            l.teacher_name = names.get(l.teacher_id)

    return lessons


# ──────────────────────────────────────────────────────────────────────
#  Single-lesson CRUD (ad-hoc + per-instance edits)
# ──────────────────────────────────────────────────────────────────────

async def create_ad_hoc_lesson(
    db: AsyncSession, *, created_by_id: int, **fields
) -> Lesson:
    lesson = Lesson(created_by_id=created_by_id, **fields)
    db.add(lesson)
    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise ValueError(
            "Slot conflict: group or teacher is already booked at this time."
        ) from exc
    await db.refresh(lesson)
    return lesson


async def update_lesson(db: AsyncSession, lesson: Lesson, **fields) -> Lesson:
    for k, v in fields.items():
        if v is not None:
            setattr(lesson, k, v)
    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise ValueError("Update would create a slot conflict.") from exc
    await db.refresh(lesson)
    return lesson


async def get_lesson(db: AsyncSession, lesson_id: int) -> Optional[Lesson]:
    stmt = (
        select(Lesson)
        .where(Lesson.id == lesson_id)
        .options(
            selectinload(Lesson.subject),
            selectinload(Lesson.period),
            selectinload(Lesson.assignments),
        )
    )
    lesson = (await db.execute(stmt)).scalar_one_or_none()
    if lesson is None:
        return None

    name_row = await db.execute(
        select(Profile.full_name).where(Profile.user_id == lesson.teacher_id)
    )
    lesson.teacher_name = name_row.scalar_one_or_none()
    return lesson


# ──────────────────────────────────────────────────────────────────────
#  Homework
# ──────────────────────────────────────────────────────────────────────

async def upsert_assignment(
    db: AsyncSession,
    *,
    lesson: Lesson,
    category: WorkCategory,
    description: str,
    due_date: Optional[date] = None,
    attachment_url: Optional[str] = None,
) -> Homework:
    """One assignment per (lesson, category) — create or update."""
    existing = next((h for h in lesson.assignments if h.category == category), None)
    if existing is None:
        existing = Homework(
            category=category,
            description=description,
            due_date=due_date,
            attachment_url=attachment_url,
        )
        lesson.assignments.append(existing)
    else:
        existing.description = description
        existing.due_date = due_date
        existing.attachment_url = attachment_url
    await db.commit()
    await db.refresh(existing)
    return existing


async def delete_assignment(db: AsyncSession, lesson: Lesson, *, category: WorkCategory) -> None:
    existing = next((h for h in lesson.assignments if h.category == category), None)
    if existing is not None:
        await db.delete(existing)
        await db.commit()


async def upsert_homework(
    db: AsyncSession,
    *,
    lesson: Lesson,
    description: str,
    due_date: Optional[date] = None,
    attachment_url: Optional[str] = None,
) -> Homework:
    """Back-compat wrapper — homework-category assignment."""
    return await upsert_assignment(
        db, lesson=lesson, category=WorkCategory.HOMEWORK,
        description=description, due_date=due_date, attachment_url=attachment_url,
    )


async def delete_homework(db: AsyncSession, lesson: Lesson) -> None:
    """Back-compat wrapper — homework-category assignment."""
    await delete_assignment(db, lesson, category=WorkCategory.HOMEWORK)


async def upsert_classwork(
    db: AsyncSession,
    *,
    lesson: Lesson,
    description: str,
    due_date: Optional[date] = None,
    attachment_url: Optional[str] = None,
) -> Homework:
    return await upsert_assignment(
        db, lesson=lesson, category=WorkCategory.CLASSWORK,
        description=description, due_date=due_date, attachment_url=attachment_url,
    )


async def delete_classwork(db: AsyncSession, lesson: Lesson) -> None:
    await delete_assignment(db, lesson, category=WorkCategory.CLASSWORK)


async def teacher_teaches_student(db: AsyncSession, teacher_id: int, student_id: int) -> bool:
    """True if `teacher_id` has ever taught a lesson in `student_id`'s class."""
    stmt = (
        select(Lesson.id)
        .join(Profile, Profile.class_group_id == Lesson.group_id)
        .where(Lesson.teacher_id == teacher_id, Profile.user_id == student_id)
        .limit(1)
    )
    return (await db.execute(stmt)).first() is not None


# ──────────────────────────────────────────────────────────────────────
#  Template → Lesson materialization
# ──────────────────────────────────────────────────────────────────────

def _iter_dates(start: date, end: date):
    cur = start
    while cur <= end:
        yield cur
        cur += timedelta(days=1)


async def generate_lessons_from_templates(
    db: AsyncSession,
    *,
    range_start: date,
    range_end: date,
    created_by_id: int,
    group_id: Optional[int] = None,
    overwrite_existing: bool = False,
) -> tuple[int, int]:
    """
    Walk every date in [range_start, range_end] and create concrete Lesson
    rows from any template whose weekday and validity window match.

    Skips slots that already have a lesson (so admins can re-run this safely
    without clobbering edits/cancellations). With `overwrite_existing=True`,
    template-derived lessons in the range are deleted first; ad-hoc lessons
    (template_id IS NULL) are always preserved.

    Returns (created_count, skipped_count).
    """
    # 1. Optionally clear template-derived lessons in the range.
    if overwrite_existing:
        del_stmt = delete(Lesson).where(
            Lesson.lesson_date >= range_start,
            Lesson.lesson_date <= range_end,
            Lesson.template_id.is_not(None),
        )
        if group_id is not None:
            del_stmt = del_stmt.where(Lesson.group_id == group_id)
        await db.execute(del_stmt)

    # 2. Load templates that could apply in the range.
    tpl_stmt = select(ScheduleTemplate).where(
        ScheduleTemplate.valid_from <= range_end,
        (ScheduleTemplate.valid_to.is_(None))
        | (ScheduleTemplate.valid_to >= range_start),
    )
    if group_id is not None:
        tpl_stmt = tpl_stmt.where(ScheduleTemplate.group_id == group_id)
    templates = list((await db.execute(tpl_stmt)).scalars().all())

    # 3. Pre-fetch already-existing (group, date, period) slots to skip cheaply.
    existing_stmt = select(
        Lesson.group_id, Lesson.lesson_date, Lesson.period_id
    ).where(
        Lesson.lesson_date >= range_start,
        Lesson.lesson_date <= range_end,
    )
    if group_id is not None:
        existing_stmt = existing_stmt.where(Lesson.group_id == group_id)
    existing = {
        (gid, d, pid) for gid, d, pid in (await db.execute(existing_stmt)).all()
    }

    created = 0
    skipped = 0
    for d in _iter_dates(range_start, range_end):
        iso_weekday = d.isoweekday()  # 1..7
        for tpl in templates:
            if tpl.day_of_week != iso_weekday:
                continue
            if tpl.valid_from > d:
                continue
            if tpl.valid_to is not None and tpl.valid_to < d:
                continue
            key = (tpl.group_id, d, tpl.period_id)
            if key in existing:
                skipped += 1
                continue
            db.add(
                Lesson(
                    template_id=tpl.id,
                    group_id=tpl.group_id,
                    subject_id=tpl.subject_id,
                    teacher_id=tpl.teacher_id,
                    period_id=tpl.period_id,
                    lesson_date=d,
                    room=tpl.room,
                    created_by_id=created_by_id,
                )
            )
            existing.add(key)  # prevents two templates colliding within this run
            created += 1

    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise ValueError(
            "Generation produced a conflict — likely a teacher double-booked "
            "by two templates in the same slot."
        ) from exc

    return created, skipped


# ──────────────────────────────────────────────────────────────────────
#  Helpers for "my schedule" lookups
# ──────────────────────────────────────────────────────────────────────

async def resolve_user_group_id(db: AsyncSession, user: User) -> Optional[int]:
    """Where a student/novice's class lives on Profile."""
    if user.profile is None:
        return None
    return user.profile.class_group_id


def week_bounds(any_day: date) -> tuple[date, date]:
    """ISO week containing `any_day` → (Monday, Sunday)."""
    monday = any_day - timedelta(days=any_day.weekday())
    return monday, monday + timedelta(days=6)


def month_bounds(any_day: date) -> tuple[date, date]:
    """Calendar month containing `any_day` → (1st, last day)."""
    first = any_day.replace(day=1)
    if first.month == 12:
        next_first = first.replace(year=first.year + 1, month=1)
    else:
        next_first = first.replace(month=first.month + 1)
    last = next_first - timedelta(days=1)
    return first, last


def compute_occurrence_dates(
    *, start: date, until: date, interval_weeks: int
) -> list[date]:
    """Every `interval_weeks`-th week from `start` to `until` inclusive."""
    if interval_weeks < 1:
        interval_weeks = 1
    step = timedelta(days=7 * interval_weeks)
    out: list[date] = []
    cur = start
    guard = 0
    while cur <= until and guard < 500:
        out.append(cur)
        cur = cur + step
        guard += 1
    return out


async def find_busy_dates(
    db: AsyncSession,
    *,
    group_id: int,
    teacher_id: int,
    period_id: int,
    dates: list[date],
) -> list[date]:
    """
    Of the candidate `dates`, return those where the GROUP or the TEACHER is
    already booked in `period_id` (matches your two uniqueness constraints:
    uq_lesson_group_slot and uq_lesson_teacher_slot).
    """
    if not dates:
        return []
    stmt = select(Lesson.lesson_date).where(
        Lesson.period_id == period_id,
        Lesson.lesson_date.in_(dates),
        (Lesson.group_id == group_id) | (Lesson.teacher_id == teacher_id),
    )
    rows = (await db.execute(stmt)).scalars().all()
    busy = sorted(set(rows))
    return busy


# ──────────────────────────────────────────────────────────────────────
#  Create a recurring series
# ──────────────────────────────────────────────────────────────────────

async def create_lesson_series(
    db: AsyncSession,
    *,
    created_by_id: int,
    group_id: int,
    subject_id: int,
    teacher_id: int,
    period_id: int,
    lesson_date: date,
    until_date: date,
    interval_weeks: int = 1,
    room: Optional[str] = None,
    topic: Optional[str] = None,
    overwrite_existing: bool = False,
) -> tuple[LessonSeries, list[date], int]:
    """
    Create a LessonSeries and materialize one Lesson per occurrence.

    Returns (series, occurrence_dates, overwritten_count).

    Raises:
      * ConflictError-style ValueError carrying busy dates when
        overwrite_existing is False and any slot is taken. The router inspects
        `exc.busy_dates` to build the 409 body.
    """
    occurrence_dates = compute_occurrence_dates(
        start=lesson_date, until=until_date, interval_weeks=interval_weeks
    )
    if not occurrence_dates:
        raise ValueError("Series produces no occurrences (check the dates).")

    busy = await find_busy_dates(
        db,
        group_id=group_id,
        teacher_id=teacher_id,
        period_id=period_id,
        dates=occurrence_dates,
    )

    overwritten = 0
    if busy:
        if not overwrite_existing:
            err = ValueError("recurring_conflict")
            # Attach structured data the router turns into a 409 body.
            err.busy_dates = busy  # type: ignore[attr-defined]
            err.total_occurrences = len(occurrence_dates)  # type: ignore[attr-defined]
            raise err
        # Overwrite: delete colliding lessons (group OR teacher) in those slots.
        del_stmt = delete(Lesson).where(
            Lesson.period_id == period_id,
            Lesson.lesson_date.in_(busy),
            (Lesson.group_id == group_id) | (Lesson.teacher_id == teacher_id),
        )
        res = await db.execute(del_stmt)
        overwritten = res.rowcount or 0

    series = LessonSeries(
        group_id=group_id,
        subject_id=subject_id,
        teacher_id=teacher_id,
        period_id=period_id,
        day_of_week=lesson_date.isoweekday(),
        interval_weeks=interval_weeks,
        start_date=lesson_date,
        until_date=until_date,
        room=room,
        topic=topic,
        created_by_id=created_by_id,
    )
    db.add(series)
    await db.flush()  # assign series.id without committing

    for d in occurrence_dates:
        db.add(
            Lesson(
                series_id=series.id,
                group_id=group_id,
                subject_id=subject_id,
                teacher_id=teacher_id,
                period_id=period_id,
                lesson_date=d,
                room=room,
                topic=topic,
                created_by_id=created_by_id,
            )
        )

    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        # Race: someone booked a slot between our check and commit.
        raise ValueError(
            "Slot conflict while creating the series — please retry."
        ) from exc

    await db.refresh(series)
    return series, occurrence_dates, overwritten


# ──────────────────────────────────────────────────────────────────────
#  Scoped delete
# ──────────────────────────────────────────────────────────────────────

async def delete_lesson_scoped(
    db: AsyncSession,
    *,
    lesson: Lesson,
    scope: str,  # "this" | "future" | "all"
) -> int:
    """
    Delete a lesson and, depending on scope, its series siblings.

      * this   → only this dated lesson
      * future → this lesson + later occurrences sharing its series_id
      * all    → every lesson in the series + the LessonSeries row

    For a lesson with no series_id, every scope behaves like "this".
    Returns the number of Lesson rows deleted.
    """
    sid = lesson.series_id

    if sid is None or scope == "this":
        await db.delete(lesson)
        await db.commit()
        return 1

    if scope == "future":
        del_stmt = delete(Lesson).where(
            Lesson.series_id == sid,
            Lesson.lesson_date >= lesson.lesson_date,
        )
        res = await db.execute(del_stmt)
        await db.commit()
        return res.rowcount or 0

    if scope == "all":
        del_stmt = delete(Lesson).where(Lesson.series_id == sid)
        res = await db.execute(del_stmt)
        count = res.rowcount or 0
        series = await db.get(LessonSeries, sid)
        if series is not None:
            await db.delete(series)
        await db.commit()
        return count

    raise ValueError(f"Unknown delete scope: {scope!r}")



# ──────────────────────────────────────────────────────────────────────
#  Overlap conflict detection (group OR teacher, same date, time overlap)
# ──────────────────────────────────────────────────────────────────────
#
# Two windows [s1,e1) and [s2,e2) overlap iff  s1 < e2  AND  s2 < e1.

async def has_overlap(
    db: AsyncSession,
    *,
    lesson_date: date,
    starts_at: time,
    ends_at: time,
    group_id: int,
    teacher_id: int,
    exclude_lesson_id: Optional[int] = None,
) -> bool:
    """True if this window collides with an existing lesson for the same
    group OR teacher on the same date. `exclude_lesson_id` skips self (edits)."""
    stmt = select(Lesson.id).where(
        Lesson.lesson_date == lesson_date,
        Lesson.starts_at < ends_at,
        Lesson.ends_at > starts_at,
        or_(Lesson.group_id == group_id, Lesson.teacher_id == teacher_id),
    )
    if exclude_lesson_id is not None:
        stmt = stmt.where(Lesson.id != exclude_lesson_id)
    return (await db.execute(stmt.limit(1))).first() is not None


async def find_overlapping_dates(
    db: AsyncSession,
    *,
    dates: list[date],
    starts_at: time,
    ends_at: time,
    group_id: int,
    teacher_id: int,
) -> list[date]:
    """Of `dates`, those where the window collides (group OR teacher)."""
    if not dates:
        return []
    stmt = select(Lesson.lesson_date).where(
        Lesson.lesson_date.in_(dates),
        Lesson.starts_at < ends_at,
        Lesson.ends_at > starts_at,
        or_(Lesson.group_id == group_id, Lesson.teacher_id == teacher_id),
    )
    rows = (await db.execute(stmt)).scalars().all()
    return sorted(set(rows))


# ──────────────────────────────────────────────────────────────────────
#  Ad-hoc lesson (free-time) — REPLACES the old create_ad_hoc_lesson
# ──────────────────────────────────────────────────────────────────────

async def create_ad_hoc_lesson(
    db: AsyncSession,
    *,
    created_by_id: int,
    group_id: int,
    subject_id: int,
    teacher_id: int,
    lesson_date: date,
    starts_at: time,
    ends_at: time,
    period_id: Optional[int] = None,
    room: Optional[str] = None,
    topic: Optional[str] = None,
) -> Lesson:
    if await has_overlap(
        db,
        lesson_date=lesson_date,
        starts_at=starts_at,
        ends_at=ends_at,
        group_id=group_id,
        teacher_id=teacher_id,
    ):
        raise ValueError(
            "Время занято: класс или преподаватель уже заняты в этот интервал."
        )

    lesson = Lesson(
        created_by_id=created_by_id,
        group_id=group_id,
        subject_id=subject_id,
        teacher_id=teacher_id,
        period_id=period_id,
        lesson_date=lesson_date,
        starts_at=starts_at,
        ends_at=ends_at,
        room=room,
        topic=topic,
    )
    db.add(lesson)
    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise ValueError("Конфликт при создании урока.") from exc
    await db.refresh(lesson)
    return lesson


# ──────────────────────────────────────────────────────────────────────
#  Update lesson — REPLACES the old update_lesson (adds overlap re-check)
# ──────────────────────────────────────────────────────────────────────

async def update_lesson(db: AsyncSession, lesson: Lesson, **fields) -> Lesson:
    """Apply non-None fields; re-check overlap if timing/teacher/date changes."""
    new_date = fields.get("lesson_date") or lesson.lesson_date
    new_start = fields.get("starts_at") or lesson.starts_at
    new_end = fields.get("ends_at") or lesson.ends_at
    new_teacher = fields.get("teacher_id") or lesson.teacher_id

    timing_changed = any(
        fields.get(k) is not None
        for k in ("lesson_date", "starts_at", "ends_at", "teacher_id")
    )
    if timing_changed:
        if new_end <= new_start:
            raise ValueError("ends_at must be after starts_at")
        if await has_overlap(
            db,
            lesson_date=new_date,
            starts_at=new_start,
            ends_at=new_end,
            group_id=lesson.group_id,
            teacher_id=new_teacher,
            exclude_lesson_id=lesson.id,
        ):
            raise ValueError("Время занято: пересечение с другим уроком.")

    for k, v in fields.items():
        if v is not None:
            setattr(lesson, k, v)
    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise ValueError("Обновление вызвало конфликт.") from exc
    await db.refresh(lesson)
    return lesson


# ──────────────────────────────────────────────────────────────────────
#  Occurrence math + recurring series (free-time)
# ──────────────────────────────────────────────────────────────────────

def compute_occurrence_dates(
    *, start: date, until: date, interval_weeks: int
) -> list[date]:
    if interval_weeks < 1:
        interval_weeks = 1
    step = timedelta(days=7 * interval_weeks)
    out, cur, guard = [], start, 0
    while cur <= until and guard < 500:
        out.append(cur)
        cur += step
        guard += 1
    return out


async def create_lesson_series(
    db: AsyncSession,
    *,
    created_by_id: int,
    group_id: int,
    subject_id: int,
    teacher_id: int,
    lesson_date: date,
    until_date: date,
    starts_at: time,
    ends_at: time,
    interval_weeks: int = 1,
    room: Optional[str] = None,
    topic: Optional[str] = None,
    overwrite_existing: bool = False,
) -> tuple[LessonSeries, list[date], int]:
    """Create a LessonSeries + one Lesson per occurrence. Returns
    (series, occurrence_dates, overwritten_count). On conflict without
    overwrite, raises ValueError with .busy_dates / .total_occurrences."""
    occurrence_dates = compute_occurrence_dates(
        start=lesson_date, until=until_date, interval_weeks=interval_weeks
    )
    if not occurrence_dates:
        raise ValueError("Серия не даёт ни одного занятия (проверьте даты).")

    busy = await find_overlapping_dates(
        db,
        dates=occurrence_dates,
        starts_at=starts_at,
        ends_at=ends_at,
        group_id=group_id,
        teacher_id=teacher_id,
    )

    overwritten = 0
    if busy:
        if not overwrite_existing:
            err = ValueError("recurring_conflict")
            err.busy_dates = busy  # type: ignore[attr-defined]
            err.total_occurrences = len(occurrence_dates)  # type: ignore[attr-defined]
            raise err
        del_stmt = delete(Lesson).where(
            Lesson.lesson_date.in_(busy),
            Lesson.starts_at < ends_at,
            Lesson.ends_at > starts_at,
            or_(Lesson.group_id == group_id, Lesson.teacher_id == teacher_id),
        )
        res = await db.execute(del_stmt)
        overwritten = res.rowcount or 0

    series = LessonSeries(
        group_id=group_id,
        subject_id=subject_id,
        teacher_id=teacher_id,
        day_of_week=lesson_date.isoweekday(),
        interval_weeks=interval_weeks,
        start_date=lesson_date,
        until_date=until_date,
        starts_at=starts_at,
        ends_at=ends_at,
        room=room,
        topic=topic,
        created_by_id=created_by_id,
    )
    db.add(series)
    await db.flush()

    for d in occurrence_dates:
        db.add(
            Lesson(
                series_id=series.id,
                group_id=group_id,
                subject_id=subject_id,
                teacher_id=teacher_id,
                lesson_date=d,
                starts_at=starts_at,
                ends_at=ends_at,
                room=room,
                topic=topic,
                created_by_id=created_by_id,
            )
        )

    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise ValueError("Конфликт при создании серии — повторите попытку.") from exc

    await db.refresh(series)
    return series, occurrence_dates, overwritten


# ──────────────────────────────────────────────────────────────────────
#  Scoped delete
# ──────────────────────────────────────────────────────────────────────

async def delete_lesson_scoped(
    db: AsyncSession, *, lesson: Lesson, scope: str
) -> int:
    sid = lesson.series_id
    if sid is None or scope == "this":
        await db.delete(lesson)
        await db.commit()
        return 1
    if scope == "future":
        res = await db.execute(
            delete(Lesson).where(
                Lesson.series_id == sid,
                Lesson.lesson_date >= lesson.lesson_date,
            )
        )
        await db.commit()
        return res.rowcount or 0
    if scope == "all":
        res = await db.execute(delete(Lesson).where(Lesson.series_id == sid))
        count = res.rowcount or 0
        series = await db.get(LessonSeries, sid)
        if series is not None:
            await db.delete(series)
        await db.commit()
        return count
    raise ValueError(f"Unknown delete scope: {scope!r}")


# ──────────────────────────────────────────────────────────────────────
#  Template materialization — REPLACES generate_lessons_from_templates
#  (stamps starts_at/ends_at from the template's period; overlap-based skip)
# ──────────────────────────────────────────────────────────────────────

def _iter_dates(start: date, end: date):
    cur = start
    while cur <= end:
        yield cur
        cur += timedelta(days=1)


async def generate_lessons_from_templates(
    db: AsyncSession,
    *,
    range_start: date,
    range_end: date,
    created_by_id: int,
    group_id: Optional[int] = None,
    overwrite_existing: bool = False,
) -> tuple[int, int]:
    from app.models import ScheduleTemplate

    if overwrite_existing:
        del_stmt = delete(Lesson).where(
            Lesson.lesson_date >= range_start,
            Lesson.lesson_date <= range_end,
            Lesson.template_id.is_not(None),
        )
        if group_id is not None:
            del_stmt = del_stmt.where(Lesson.group_id == group_id)
        await db.execute(del_stmt)

    tpl_stmt = select(ScheduleTemplate).where(
        ScheduleTemplate.valid_from <= range_end,
        (ScheduleTemplate.valid_to.is_(None))
        | (ScheduleTemplate.valid_to >= range_start),
    )
    if group_id is not None:
        tpl_stmt = tpl_stmt.where(ScheduleTemplate.group_id == group_id)
    templates = list((await db.execute(tpl_stmt)).scalars().all())

    period_ids = {t.period_id for t in templates}
    period_times: dict[int, tuple[time, time]] = {}
    if period_ids:
        rows = await db.execute(
            select(TimePeriod.id, TimePeriod.starts_at, TimePeriod.ends_at).where(
                TimePeriod.id.in_(period_ids)
            )
        )
        for pid, s, e in rows.all():
            period_times[pid] = (s, e)

    created = 0
    skipped = 0
    for d in _iter_dates(range_start, range_end):
        iso_weekday = d.isoweekday()
        for tpl in templates:
            if tpl.day_of_week != iso_weekday:
                continue
            if tpl.valid_from > d:
                continue
            if tpl.valid_to is not None and tpl.valid_to < d:
                continue
            times = period_times.get(tpl.period_id)
            if times is None:
                skipped += 1
                continue
            s, e = times
            if await has_overlap(
                db,
                lesson_date=d,
                starts_at=s,
                ends_at=e,
                group_id=tpl.group_id,
                teacher_id=tpl.teacher_id,
            ):
                skipped += 1
                continue
            db.add(
                Lesson(
                    template_id=tpl.id,
                    group_id=tpl.group_id,
                    subject_id=tpl.subject_id,
                    teacher_id=tpl.teacher_id,
                    period_id=tpl.period_id,
                    lesson_date=d,
                    starts_at=s,
                    ends_at=e,
                    room=tpl.room,
                    created_by_id=created_by_id,
                )
            )
            created += 1

    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise ValueError("Генерация вызвала конфликт.") from exc

    return created, skipped

# ──────────────────────────────────────────────────────────────────────
#  Class-group management (read one, students, lesson count, update,
#  reassign lessons, delete lessons, delete group)
#
#  Append these to app/services/schedule_service.py.
#  They rely on names already imported there: select, delete, func?, ...
#  NOTE: `func` is NOT imported in schedule_service yet — add it to the
#  top-level sqlalchemy import:  from sqlalchemy import and_, delete, func, or_, select
# ──────────────────────────────────────────────────────────────────────

async def get_class_group(db: AsyncSession, group_id: int) -> Optional[ClassGroup]:
    return await db.get(ClassGroup, group_id)


async def get_group_students(db: AsyncSession, group_id: int) -> list[User]:
    """All users whose profile points at this class group."""
    stmt = (
        select(User)
        .join(Profile, Profile.user_id == User.id)
        .where(Profile.class_group_id == group_id)
        .options(selectinload(User.profile))
        .order_by(User.id.desc())
    )
    return list((await db.execute(stmt)).scalars().unique().all())


async def count_group_students(db: AsyncSession, group_id: int) -> int:
    stmt = select(func.count(Profile.user_id)).where(
        Profile.class_group_id == group_id
    )
    return int((await db.execute(stmt)).scalar_one())


async def count_group_lessons(db: AsyncSession, group_id: int) -> int:
    stmt = select(func.count(Lesson.id)).where(Lesson.group_id == group_id)
    return int((await db.execute(stmt)).scalar_one())


async def update_class_group(
    db: AsyncSession, group: ClassGroup, **fields
) -> ClassGroup:
    """Apply non-None fields (name, academic_year, homeroom_teacher_id, is_active)."""
    for k, v in fields.items():
        if v is not None:
            setattr(group, k, v)
    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise ValueError("Не удалось обновить класс (возможен конфликт).") from exc
    await db.refresh(group)
    return group


async def reassign_group_lessons(
    db: AsyncSession,
    *,
    source_group_id: int,
    target_group_id: int,
) -> tuple[int, list[int]]:
    """
    Move every lesson of `source_group_id` to `target_group_id`.

    A lesson is moved only if it doesn't collide (same teacher OR the target
    group already busy) at its date/time in the target. Colliding lessons are
    left untouched.

    Returns (moved_count, conflicting_lesson_ids).
    """
    stmt = select(Lesson).where(Lesson.group_id == source_group_id)
    lessons = list((await db.execute(stmt)).scalars().all())

    moved = 0
    conflicts: list[int] = []
    for lesson in lessons:
        collides = await has_overlap(
            db,
            lesson_date=lesson.lesson_date,
            starts_at=lesson.starts_at,
            ends_at=lesson.ends_at,
            group_id=target_group_id,
            teacher_id=lesson.teacher_id,
            exclude_lesson_id=lesson.id,
        )
        if collides:
            conflicts.append(lesson.id)
            continue
        lesson.group_id = target_group_id
        moved += 1

    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise ValueError("Конфликт при переносе уроков — повторите попытку.") from exc

    return moved, conflicts


async def delete_group_lessons(db: AsyncSession, group_id: int) -> int:
    """Delete every lesson belonging to the group. Returns rows deleted."""
    res = await db.execute(delete(Lesson).where(Lesson.group_id == group_id))
    await db.commit()
    return res.rowcount or 0


async def unassign_group_students(db: AsyncSession, group_id: int) -> int:
    """Null out class_group_id for every student in the group. Returns count."""
    students = await get_group_students(db, group_id)
    n = 0
    for u in students:
        if u.profile is not None:
            u.profile.class_group_id = None
            n += 1
    if n:
        await db.commit()
    return n


async def delete_class_group(
    db: AsyncSession, group: ClassGroup, *, force: bool = False
) -> None:
    """
    Delete a class group.

    Without force: refuses (ValueError) if the group still has students or
    lessons — the caller is expected to resolve those first.

    With force: detaches any remaining students (class_group_id → NULL) and
    deletes any remaining lessons, then removes the group.
    """
    students = await count_group_students(db, group.id)
    lessons = await count_group_lessons(db, group.id)

    if not force and (students or lessons):
        err = ValueError("group_not_empty")
        err.students = students      # type: ignore[attr-defined]
        err.lessons = lessons        # type: ignore[attr-defined]
        raise err

    if force:
        if students:
            await unassign_group_students(db, group.id)
        if lessons:
            await delete_group_lessons(db, group.id)

    await db.delete(group)
    await db.commit()


async def delete_subject(db, subject_id: int, *, force: bool = False, delete_lessons: bool = False):
    """
    Soft-delete a subject (is_active=False).
      * None - not found.
      * dict - lessons exist and force=False: {"detail": "subject_in_use", "lessons": N}.
      * True - the subject is hidden. If delete_lessons=True, its lessons and
               series are deleted, otherwise the lessons stay in the schedule.
    """
    subject = await db.get(Subject, subject_id)
    if subject is None:
        return None

    lesson_count = await db.scalar(
        select(func.count()).select_from(Lesson)
        .where(Lesson.subject_id == subject_id)
    )

    if lesson_count and not force:
        return {"detail": "subject_in_use", "lessons": int(lesson_count)}

    if lesson_count and delete_lessons:
        await db.execute(sa_delete(Lesson).where(Lesson.subject_id == subject_id))
        await db.execute(sa_delete(LessonSeries).where(LessonSeries.subject_id == subject_id))

    subject.is_active = False
    await db.commit()
    return True