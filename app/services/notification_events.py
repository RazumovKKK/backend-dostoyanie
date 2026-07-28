"""Concrete notification events: who gets notified and with what text."""

from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Lesson, Homework, Profile, User
from app.models.notifications import NotificationType
from app.core.roles import UserRole
from app.services import notification_service


# ── Targeted events (called from business logic) ──────────────────

async def notify_grade_posted(db: AsyncSession, *, student_id: int, subject_name: str, value: int):
    """To the student and their parents - a grade was posted."""
    recipients = [student_id]
    parents = await _parents_of(db, student_id)
    recipients += [p.id for p in parents]

    for uid in recipients:
        await notification_service.create_notification(
            db, user_id=uid, type=NotificationType.GRADE_POSTED,
            title=f"Новая оценка: {value} по предмету «{subject_name}»",
            body=f"Выставлена оценка {value} по предмету «{subject_name}».",
            link="/page/grades",
        )


async def notify_submission_received(
    db: AsyncSession, *, teacher_id: int, student_name: str, subject_name: str, category: str,
):
    """To the teacher - a student submitted work, awaiting review."""
    label = "домашнее задание" if category == "homework" else "классную работу"
    await notification_service.create_notification(
        db, user_id=teacher_id, type=NotificationType.SUBMISSION_RECEIVED,
        title=f"{student_name} сдал(а) {label}",
        body=f"{student_name} сдал(а) {label} по предмету «{subject_name}» — ждёт проверки.",
        link="/page/grades",
    )


async def notify_work_reviewed(
    db: AsyncSession, *, student_id: int, subject_name: str, category: str,
    status: str, comment: str | None = None,
):
    """To the student and parents - work was reviewed (no grade, or returned for revision)."""
    label = "домашнее задание" if category == "homework" else "классную работу"
    verb = "вернул(а) на доработку" if status == "returned" else "проверил(а)"
    body = f"Учитель {verb} {label} по предмету «{subject_name}»."
    if comment:
        body += f" Комментарий: {comment}"
    recipients = [student_id] + [p.id for p in await _parents_of(db, student_id)]
    for uid in recipients:
        await notification_service.create_notification(
            db, user_id=uid, type=NotificationType.WORK_REVIEWED,
            title=f"Работа проверена: {subject_name}",
            body=body, link="/page/diary",
        )


async def notify_lesson_added(
    db: AsyncSession, *, group_id: int, subject_name: str, on_date: date, count: int = 1,
):
    """To the class students and their parents - a lesson (or series) was added to the schedule."""
    student_ids = await _student_ids_of_group(db, group_id)
    if not student_ids:
        return 0
    recipients = list(student_ids)
    for sid in student_ids:
        recipients += [p.id for p in await _parents_of(db, sid)]

    if count > 1:
        title = "Изменения в расписании"
        body = f"В расписание добавлено уроков: {count}. Проверьте расписание."
    else:
        title = "Новый урок в расписании"
        body = f"Добавлен урок «{subject_name}» на {on_date.strftime('%d.%m.%Y')}."

    return await notification_service.bulk_notify(
        db, user_ids=recipients, type=NotificationType.SCHEDULE_CHANGED,
        title=title, body=body, link="/page/schedule",
        dedup_key=f"lesson-added-{group_id}-{on_date.isoformat()}-{count}",
    )


async def notify_absence(db: AsyncSession, *, student_id: int, subject_name: str, on_date: date):
    """To parents - the child missed a lesson (unexcused)."""
    parents = await _parents_of(db, student_id)
    for p in parents:
        await notification_service.create_notification(
            db, user_id=p.id, type=NotificationType.ABSENCE,
            title="Пропуск урока",
            body=f"Ваш ребёнок отсутствовал на уроке «{subject_name}» {on_date.strftime('%d.%m.%Y')}.",
            link="/page/schedule",
            dedup_key=f"{student_id}-{on_date.isoformat()}-{subject_name}",
        )


# ── Scheduled events (triggered by the scheduler) ────────────────────────

async def notify_lessons_tomorrow(db: AsyncSession):
    """Morning digest: who has lessons tomorrow."""
    tomorrow = date.today() + timedelta(days=1)
    dedup = tomorrow.isoformat()

    # tomorrow's lessons grouped by class
    stmt = select(Lesson).where(Lesson.lesson_date == tomorrow)
    lessons = list((await db.execute(stmt)).scalars().all())
    if not lessons:
        return 0

    by_group: dict[int, list] = {}
    for l in lessons:
        by_group.setdefault(l.group_id, []).append(l)

    created = 0
    for group_id, group_lessons in by_group.items():
        n = len(group_lessons)
        # class students + their parents
        student_ids = await _student_ids_of_group(db, group_id)
        recipients = list(student_ids)
        for sid in student_ids:
            recipients += [p.id for p in await _parents_of(db, sid)]

        created += await notification_service.bulk_notify(
            db, user_ids=recipients, type=NotificationType.LESSONS_TOMORROW,
            title=f"Завтра {n} урок(ов)",
            body=f"На завтра, {tomorrow.strftime('%d.%m.%Y')}, запланировано уроков: {n}.",
            link="/page/schedule", dedup_key=dedup,
        )
    return created


async def notify_homework_due(db: AsyncSession):
    """Homework due tomorrow. To the student and parents."""
    tomorrow = date.today() + timedelta(days=1)
    dedup = tomorrow.isoformat()

    stmt = (
        select(Homework, Lesson)
        .join(Lesson, Lesson.id == Homework.lesson_id)
        .where(Homework.due_date == tomorrow)
    )
    rows = (await db.execute(stmt)).all()

    created = 0
    for hw, lesson in rows:
        label = "домашнее задание" if hw.category == "homework" else "классную работу"
        student_ids = await _student_ids_of_group(db, lesson.group_id)
        recipients = list(student_ids)
        for sid in student_ids:
            recipients += [p.id for p in await _parents_of(db, sid)]
        created += await notification_service.bulk_notify(
            db, user_ids=recipients, type=NotificationType.HOMEWORK_DUE,
            title=f"Завтра срок сдачи: {label}",
            body=f"Завтра нужно сдать {label}. {hw.description or ''}".strip(),
            link="/page/diary", dedup_key=f"{dedup}-{hw.id}",
        )
    return created


async def notify_academic_year_setup(db: AsyncSession):
    """
    Early September - remind admins to set up holidays and moved days off if
    the current academic year is missing or has no manual moved days.
    """
    from app.services import academic_service
    from app.models.academic import PeriodType

    today = date.today()
    # send only in September
    if today.month != 9:
        return 0

    year = await academic_service.get_current_year(db)
    dedup = f"setup-{today.year}"

    need_setup = (
        year is None
        or not any(p.kind == PeriodType.QUARTER for p in year.periods)
    )
    if not need_setup:
        return 0

    admins = await _admin_ids(db)
    return await notification_service.bulk_notify(
        db, user_ids=admins, type=NotificationType.ACADEMIC_YEAR_SETUP,
        title="Начался новый учебный год",
        body="Пожалуйста, настройте четверти, каникулы и проверьте переносы "
             "праздничных дней в разделе «Учебный план».",
        link="/admin/academic", dedup_key=dedup,
    )


# ── helpers ─────────────────────────────────────────────────────────

async def _parents_of(db: AsyncSession, student_id: int) -> list[User]:
    from app.models.user import ParentChild
    stmt = (
        select(User)
        .join(ParentChild, ParentChild.parent_id == User.id)
        .where(ParentChild.child_id == student_id)
    )
    return list((await db.execute(stmt)).scalars().unique().all())


async def _student_ids_of_group(db: AsyncSession, group_id: int) -> list[int]:
    stmt = select(User.id).join(Profile, Profile.user_id == User.id).where(
        Profile.class_group_id == group_id
    )
    return [uid for (uid,) in (await db.execute(stmt)).all()]


async def _admin_ids(db: AsyncSession) -> list[int]:
    stmt = select(User.id).where(
        User.role.in_([UserRole.ADMIN, UserRole.DEPUTY_ADMIN, UserRole.SUPERADMIN])
    )
    return [uid for (uid,) in (await db.execute(stmt)).all()]