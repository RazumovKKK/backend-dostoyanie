"""Gradebook domain service: grades, attendance, submissions, summaries."""

from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models import (
    Grade, Attendance, HomeworkMaterial, HomeworkSubmission, SubmissionAttachment,
    HomeworkVisibilityLock, Homework, Lesson, Profile, User,
)
from app.models.gradebook import SubmissionStatus, VisibilityLockLevel


# ── Grades ──────────────────────────────────────────────────────────

async def create_grade(db: AsyncSession, *, created_by_id: int, **fields) -> Grade:
    g = Grade(created_by_id=created_by_id, **fields)
    db.add(g)
    await db.commit()
    await db.refresh(g)
    return g


async def update_grade(db: AsyncSession, grade: Grade, **fields) -> Grade:
    for k, v in fields.items():
        if v is not None:
            setattr(grade, k, v)
    await db.commit()
    await db.refresh(grade)
    return grade


async def delete_grade(db: AsyncSession, grade: Grade) -> None:
    await db.delete(grade)
    await db.commit()


async def get_grade(db: AsyncSession, grade_id: int) -> Optional[Grade]:
    return await db.get(Grade, grade_id)


async def list_grades_for_lesson(db: AsyncSession, lesson_id: int) -> list[Grade]:
    stmt = select(Grade).where(Grade.lesson_id == lesson_id)
    return list((await db.execute(stmt)).scalars().all())


async def list_grades_for_student(db: AsyncSession, student_id: int) -> list[dict]:
    """A student's grades with subject name and lesson date - for the grade diary."""
    stmt = (
        select(Grade, Lesson)
        .join(Lesson, Lesson.id == Grade.lesson_id)
        .where(Grade.student_id == student_id)
        .options(selectinload(Lesson.subject))
        .order_by(Grade.created_at.desc())
    )
    rows = (await db.execute(stmt)).all()
    return [
        {
            "id": g.id, "lesson_id": g.lesson_id, "student_id": g.student_id,
            "category": g.category, "value": g.value, "comment": g.comment,
            "attachment_url": g.attachment_url, "submission_id": g.submission_id,
            "created_at": g.created_at,
            "subject_name": lesson.subject.name if lesson.subject else None,
            "lesson_date": lesson.lesson_date,
        }
        for g, lesson in rows
    ]


async def list_grades_for_lessons(db: AsyncSession, lesson_ids: list[int]) -> list[Grade]:
    """All grades for a set of lessons - for the gradebook grid over a period."""
    if not lesson_ids:
        return []
    stmt = select(Grade).where(Grade.lesson_id.in_(lesson_ids))
    return list((await db.execute(stmt)).scalars().all())


# ── Attendance ──────────────────────────────────────────────────────

async def upsert_attendance(
    db: AsyncSession, *, created_by_id: int,
    lesson_id: int, student_id: int, status, late_minutes=None, comment=None,
) -> Attendance:
    """One mark per (lesson, student) - create or update."""
    stmt = select(Attendance).where(
        Attendance.lesson_id == lesson_id,
        Attendance.student_id == student_id,
    )
    row = (await db.execute(stmt)).scalar_one_or_none()
    if row is None:
        row = Attendance(
            lesson_id=lesson_id, student_id=student_id, status=status,
            late_minutes=late_minutes, comment=comment, created_by_id=created_by_id,
        )
        db.add(row)
    else:
        row.status = status
        row.late_minutes = late_minutes
        row.comment = comment
    await db.commit()
    await db.refresh(row)
    return row


async def delete_attendance(db: AsyncSession, lesson_id: int, student_id: int) -> bool:
    """Remove an attendance mark (the "Clear" button). False if there was none."""
    row = (await db.execute(
        select(Attendance).where(
            Attendance.lesson_id == lesson_id,
            Attendance.student_id == student_id,
        )
    )).scalar_one_or_none()
    if row is None:
        return False
    await db.delete(row)
    await db.commit()
    return True


async def list_attendance_for_lesson(db: AsyncSession, lesson_id: int) -> list[Attendance]:
    stmt = select(Attendance).where(Attendance.lesson_id == lesson_id)
    return list((await db.execute(stmt)).scalars().all())


async def list_attendance_for_lessons(db: AsyncSession, lesson_ids: list[int]) -> list[Attendance]:
    if not lesson_ids:
        return []
    stmt = select(Attendance).where(Attendance.lesson_id.in_(lesson_ids))
    return list((await db.execute(stmt)).scalars().all())


# ── Homework materials ──────────────────────────────────────────────

async def add_material(db: AsyncSession, *, homework_id: int, title: str, url: str, kind: str) -> HomeworkMaterial:
    # guard against column overflow (title 255 / url 512)
    m = HomeworkMaterial(homework_id=homework_id, title=(title or "")[:255], url=(url or "")[:512], kind=(kind or "file")[:16])
    db.add(m)
    await db.commit()
    await db.refresh(m)
    return m


async def add_material_upload(
    db: AsyncSession, *, homework_id: int, title: str, kind: str,
    storage_key: str, filename: str, content_type: str, size_bytes: int,
) -> HomeworkMaterial:
    m = HomeworkMaterial(
        homework_id=homework_id, title=title, kind=kind,
        storage_key=storage_key, filename=filename,
        content_type=content_type, size_bytes=size_bytes,
    )
    db.add(m)
    await db.commit()
    await db.refresh(m)
    return m


async def list_materials(db: AsyncSession, homework_id: int) -> list[HomeworkMaterial]:
    stmt = select(HomeworkMaterial).where(HomeworkMaterial.homework_id == homework_id)
    return list((await db.execute(stmt)).scalars().all())


async def delete_material(db: AsyncSession, material_id: int) -> bool:
    m = await db.get(HomeworkMaterial, material_id)
    if m is None:
        return False
    await db.delete(m)
    await db.commit()
    return True


# ── Homework submissions ────────────────────────────────────────────

async def submit_homework(
    db: AsyncSession, *, homework_id: int, student_id: int, comment=None,
) -> HomeworkSubmission:
    """
    A student submits work. If they already submitted, update the existing row
    and clear old attachments (a resubmit replaces files rather than adding to them).
    """
    stmt = select(HomeworkSubmission).where(
        HomeworkSubmission.homework_id == homework_id,
        HomeworkSubmission.student_id == student_id,
    )
    row = (await db.execute(stmt)).scalar_one_or_none()
    now = datetime.now(timezone.utc)
    if row is None:
        row = HomeworkSubmission(
            homework_id=homework_id, student_id=student_id,
            status=SubmissionStatus.SUBMITTED, comment=comment, submitted_at=now,
        )
        db.add(row)
        await db.flush()  # assign row.id before we can re-select it below
    else:
        row.status = SubmissionStatus.SUBMITTED
        row.comment = comment
        row.submitted_at = now
        await db.execute(
            delete(SubmissionAttachment).where(SubmissionAttachment.submission_id == row.id)
        )
    await db.commit()
    # Plain refresh() only reloads scalar columns, not relationships — and
    # response serialization (SubmissionRead.attachments) needs .attachments
    # eagerly loaded, or it 500s with MissingGreenlet on an async session.
    return await get_submission(db, row.id)


async def add_submission_link(
    db: AsyncSession, *, submission_id: int, external_url: str, kind: str = "link",
    uploaded_by_id: Optional[int] = None,
) -> SubmissionAttachment:
    a = SubmissionAttachment(
        submission_id=submission_id, external_url=external_url, kind=kind,
        uploaded_by_id=uploaded_by_id,
    )
    db.add(a)
    await db.commit()
    await db.refresh(a)
    return a


async def add_submission_upload(
    db: AsyncSession, *, submission_id: int, kind: str,
    storage_key: str, filename: str, content_type: str, size_bytes: int,
    uploaded_by_id: Optional[int] = None,
) -> SubmissionAttachment:
    a = SubmissionAttachment(
        submission_id=submission_id, kind=kind, storage_key=storage_key,
        filename=filename, content_type=content_type, size_bytes=size_bytes,
        uploaded_by_id=uploaded_by_id,
    )
    db.add(a)
    await db.commit()
    await db.refresh(a)
    return a


async def get_submission(db: AsyncSession, submission_id: int) -> Optional[HomeworkSubmission]:
    stmt = (
        select(HomeworkSubmission)
        .where(HomeworkSubmission.id == submission_id)
        .options(selectinload(HomeworkSubmission.attachments))
    )
    return (await db.execute(stmt)).scalar_one_or_none()


async def list_submissions_for_homework(db: AsyncSession, homework_id: int) -> list[HomeworkSubmission]:
    stmt = (
        select(HomeworkSubmission)
        .where(HomeworkSubmission.homework_id == homework_id)
        .options(selectinload(HomeworkSubmission.attachments))
    )
    return list((await db.execute(stmt)).scalars().all())


async def get_submission_attachment(db: AsyncSession, attachment_id: int) -> Optional[SubmissionAttachment]:
    """Fetch for an ownership check — check permission on the result BEFORE deleting."""
    return await db.get(SubmissionAttachment, attachment_id)


async def delete_submission_attachment_row(db: AsyncSession, attachment: SubmissionAttachment) -> None:
    await db.delete(attachment)
    await db.commit()


async def grade_submission(
    db: AsyncSession, submission: HomeworkSubmission, *,
    created_by_id: int, status, grade_value=None, grade_comment=None,
) -> HomeworkSubmission:
    """
    A teacher reviews a submission. If grade_value is passed, a HOMEWORK-category
    grade is created automatically for that homework's lesson (this is the
    "auto-sync of work statuses with the gradebook").
    """
    submission.status = status
    if grade_value is not None:
        # find the lesson the homework/classwork is tied to
        hw = await db.get(Homework, submission.homework_id)
        if hw is not None:
            g = Grade(
                lesson_id=hw.lesson_id,
                student_id=submission.student_id,
                category=hw.category,
                value=grade_value,
                comment=grade_comment,
                submission_id=submission.id,
                created_by_id=created_by_id,
            )
            db.add(g)
    await db.commit()
    # Same MissingGreenlet trap as submit_homework() — refresh() doesn't
    # reload relationships, and commit() expires them, so re-fetch eagerly.
    return await get_submission(db, submission.id)


# ── Summary: who completed / who did not ─────────────────────────────

async def homework_summary(db: AsyncSession, homework_id: int) -> dict:
    """
    Homework summary: the lesson's class students with their submission status.
    A student without a submission row counts as "not done" (assigned).
    """
    hw = await db.get(Homework, homework_id)
    if hw is None:
        return None
    lesson = await db.get(Lesson, hw.lesson_id)
    if lesson is None:
        return None

    # all students of the class
    stmt = (
        select(User.id, Profile.full_name)
        .join(Profile, Profile.user_id == User.id)
        .where(Profile.class_group_id == lesson.group_id)
    )
    students = (await db.execute(stmt)).all()

    # existing submissions + their grades
    subs = await list_submissions_for_homework(db, homework_id)
    sub_by_student = {s.student_id: s for s in subs}

    grade_stmt = select(Grade).where(
        Grade.lesson_id == lesson.id,
        Grade.category == hw.category,
    )
    grades = (await db.execute(grade_stmt)).scalars().all()
    grade_by_student = {g.student_id: g.value for g in grades}

    out_students = []
    done = 0
    for uid, name in students:
        sub = sub_by_student.get(uid)
        status = sub.status if sub else SubmissionStatus.ASSIGNED
        if sub and sub.status in (SubmissionStatus.SUBMITTED, SubmissionStatus.GRADED):
            done += 1
        out_students.append({
            "student_id": uid,
            "full_name": name,
            "status": status,
            "grade_value": grade_by_student.get(uid),
        })

    total = len(out_students)
    return {
        "homework_id": homework_id,
        "total": total,
        "done": done,
        "not_done": total - done,
        "students": out_students,
    }

# ── Statistics ──────────────────────────────────────────────────────

def _sou_from_counts(n5: int, n4: int, n3: int, n2: int) -> Optional[float]:
    """Learning level (SOU) by Simonov, %. None if there are no grades."""
    total = n5 + n4 + n3 + n2
    if total == 0:
        return None
    score = n5 * 1.0 + n4 * 0.64 + n3 * 0.36 + n2 * 0.16
    return round(score / total * 100, 1)


def _avg_from_counts(n5: int, n4: int, n3: int, n2: int) -> Optional[float]:
    total = n5 + n4 + n3 + n2
    if total == 0:
        return None
    return round((5 * n5 + 4 * n4 + 3 * n3 + 2 * n2) / total, 2)


async def class_stats_for_period(
    db: AsyncSession,
    *,
    group_id: int,
    range_start,
    range_end,
    quarter_index=None,
) -> dict:
    """
    Full class statistics for the period [range_start, range_end].

    Takes all class lessons in the range, all grades and attendance for them,
    and computes aggregates for the class and for each student.
    """
    from app.models import Lesson, Profile, User
    from app.models.gradebook import AttendanceStatus, SubmissionStatus, WorkCategory

    # 1. class lessons for the period
    lesson_stmt = select(Lesson.id).where(
        Lesson.group_id == group_id,
        Lesson.lesson_date >= range_start,
        Lesson.lesson_date <= range_end,
    )
    lesson_ids = [r for (r,) in (await db.execute(lesson_stmt)).all()]

    # 2. class students
    stu_stmt = (
        select(User.id, Profile.full_name)
        .join(Profile, Profile.user_id == User.id)
        .where(Profile.class_group_id == group_id)
        .order_by(Profile.full_name)
    )
    students = (await db.execute(stu_stmt)).all()
    student_ids = [uid for uid, _ in students]

    # 3. grades and attendance for those lessons
    grades = await list_grades_for_lessons(db, lesson_ids) if lesson_ids else []
    attendance = await list_attendance_for_lessons(db, lesson_ids) if lesson_ids else []

    # ── per-student aggregates ──
    per_student = {}
    for uid, name in students:
        per_student[uid] = {
            "student_id": uid, "full_name": name,
            "n5": 0, "n4": 0, "n3": 0, "n2": 0,
            "absences": 0, "excused": 0, "lates": 0,
        }

    for g in grades:
        s = per_student.get(g.student_id)
        if s is None:
            continue
        if g.value == 5: s["n5"] += 1
        elif g.value == 4: s["n4"] += 1
        elif g.value == 3: s["n3"] += 1
        elif g.value == 2: s["n2"] += 1

    for a in attendance:
        s = per_student.get(a.student_id)
        if s is None:
            continue
        if a.status == AttendanceStatus.ABSENT: s["absences"] += 1
        elif a.status == AttendanceStatus.EXCUSED: s["excused"] += 1
        elif a.status == AttendanceStatus.LATE: s["lates"] += 1

    # % of on-time homework per student: homework of the period's lessons that has
    # a submission with status SUBMITTED/GRADED. On time = submitted_at <= due_date.
    from app.models import Homework
    hw_stmt = (
        select(Homework).where(
            Homework.lesson_id.in_(lesson_ids), Homework.category == WorkCategory.HOMEWORK,
        )
        if lesson_ids else None
    )
    homeworks = list((await db.execute(hw_stmt)).scalars().all()) if lesson_ids else []
    hw_ids = [h.id for h in homeworks]
    due_by_hw = {h.id: h.due_date for h in homeworks}

    subs = []
    if hw_ids:
        sub_stmt = select(HomeworkSubmission).where(HomeworkSubmission.homework_id.in_(hw_ids))
        subs = list((await db.execute(sub_stmt)).scalars().all())

    # per student: total homework in the period and how much was submitted on time
    total_hw = len(hw_ids)
    on_time = {uid: 0 for uid in student_ids}
    for sub in subs:
        if sub.student_id not in on_time:
            continue
        if sub.status in (SubmissionStatus.SUBMITTED, SubmissionStatus.GRADED):
            due = due_by_hw.get(sub.homework_id)
            ok = True
            if due is not None and sub.submitted_at is not None:
                ok = sub.submitted_at.date() <= due
            if ok:
                on_time[sub.student_id] += 1

    # ── assemble StudentStats + class counters ──
    cls_n5 = cls_n4 = cls_n3 = cls_n2 = 0
    att = {"present": 0, "absent": 0, "late": 0, "excused": 0}
    for a in attendance:
        if a.status == AttendanceStatus.PRESENT: att["present"] += 1
        elif a.status == AttendanceStatus.ABSENT: att["absent"] += 1
        elif a.status == AttendanceStatus.LATE: att["late"] += 1
        elif a.status == AttendanceStatus.EXCUSED: att["excused"] += 1

    students_out = []
    # class quality/performance is computed over students who have grades
    passing = 0        # no failing grades
    quality = 0        # only 4/5 on average
    rated_students = 0

    for uid, name in students:
        s = per_student[uid]
        cls_n5 += s["n5"]; cls_n4 += s["n4"]; cls_n3 += s["n3"]; cls_n2 += s["n2"]
        gc = s["n5"] + s["n4"] + s["n3"] + s["n2"]
        avg = _avg_from_counts(s["n5"], s["n4"], s["n3"], s["n2"])
        sou = _sou_from_counts(s["n5"], s["n4"], s["n3"], s["n2"])

        # performance/quality is computed from the student's average grade
        if gc > 0:
            rated_students += 1
            if s["n2"] == 0:
                passing += 1
            if avg is not None and avg >= 3.5:  # "good and excellent" - average >= 3.5
                quality += 1

        hw_pct = round(on_time[uid] / total_hw * 100, 1) if total_hw else None

        students_out.append({
            "student_id": uid, "full_name": name,
            "average": avg, "sou": sou, "grades_count": gc,
            "absences": s["absences"], "excused": s["excused"], "lates": s["lates"],
            "hw_on_time_pct": hw_pct,
        })

    cls_total = cls_n5 + cls_n4 + cls_n3 + cls_n2

    return {
        "group_id": group_id,
        "quarter_index": quarter_index,
        "range_start": range_start,
        "range_end": range_end,
        "students_count": len(students),
        "average": _avg_from_counts(cls_n5, cls_n4, cls_n3, cls_n2),
        "performance_pct": round(passing / rated_students * 100, 1) if rated_students else None,
        "quality_pct": round(quality / rated_students * 100, 1) if rated_students else None,
        "sou_pct": _sou_from_counts(cls_n5, cls_n4, cls_n3, cls_n2),
        "distribution": {
            "five": cls_n5, "four": cls_n4, "three": cls_n3, "two": cls_n2, "total": cls_total,
        },
        "attendance": {
            "present": att["present"], "absent": att["absent"],
            "late": att["late"], "excused": att["excused"],
            "total": att["present"] + att["absent"] + att["late"] + att["excused"],
        },
        "students": students_out,
    }


# ── Diary: assignments feed ────────────────────────────────────────────

async def list_assignments(
    db: AsyncSession, *, student_id: int, category: Optional[str] = None,
    subject_id: Optional[int] = None, teacher_id: Optional[int] = None,
    sort: str = "date",
) -> list[dict]:
    """
    Assignments (homework/classwork) for a student's class, with the student's
    own submission (if any) and its grade. Used both by the student/parent
    (student_id is the student/child) and by a teacher viewing per student
    (in which case teacher_id further narrows to that teacher's lessons).
    """
    profile = (await db.execute(
        select(Profile).where(Profile.user_id == student_id)
    )).scalar_one_or_none()
    if profile is None or profile.class_group_id is None:
        return []

    stmt = (
        select(Homework, Lesson)
        .join(Lesson, Lesson.id == Homework.lesson_id)
        .where(Lesson.group_id == profile.class_group_id)
    )
    if category is not None:
        stmt = stmt.where(Homework.category == category)
    if subject_id is not None:
        stmt = stmt.where(Lesson.subject_id == subject_id)
    if teacher_id is not None:
        stmt = stmt.where(Lesson.teacher_id == teacher_id)
    stmt = stmt.order_by(
        Lesson.subject_id if sort == "subject" else Homework.due_date.is_(None),
        Homework.due_date.desc(),
        Lesson.lesson_date.desc(),
    )

    rows = (await db.execute(stmt)).all()
    hw_ids = [hw.id for hw, _ in rows]
    lesson_ids = [lesson.id for _, lesson in rows]

    subs_by_hw: dict[int, HomeworkSubmission] = {}
    if hw_ids:
        sub_stmt = (
            select(HomeworkSubmission)
            .where(
                HomeworkSubmission.homework_id.in_(hw_ids),
                HomeworkSubmission.student_id == student_id,
            )
            .options(selectinload(HomeworkSubmission.attachments))
        )
        for s in (await db.execute(sub_stmt)).scalars().all():
            subs_by_hw[s.homework_id] = s

    grade_by_lesson_category: dict[tuple[int, str], Grade] = {}
    if lesson_ids:
        grade_stmt = select(Grade).where(
            Grade.lesson_id.in_(lesson_ids), Grade.student_id == student_id,
        )
        for g in (await db.execute(grade_stmt)).scalars().all():
            grade_by_lesson_category[(g.lesson_id, g.category)] = g

    materials_by_hw: dict[int, list] = {}
    if hw_ids:
        mat_stmt = select(HomeworkMaterial).where(HomeworkMaterial.homework_id.in_(hw_ids))
        for m in (await db.execute(mat_stmt)).scalars().all():
            materials_by_hw.setdefault(m.homework_id, []).append(m)

    out = []
    for hw, lesson in rows:
        sub = subs_by_hw.get(hw.id)
        grade = grade_by_lesson_category.get((lesson.id, hw.category))
        out.append({
            "homework_id": hw.id,
            "lesson_id": lesson.id,
            "category": hw.category,
            "subject_id": lesson.subject_id,
            "description": hw.description,
            "due_date": hw.due_date,
            "lesson_date": lesson.lesson_date,
            "materials": [
                {
                    "id": m.id, "title": m.title, "kind": m.kind,
                    "url": m.url, "download_url": m.download_url,
                    "filename": m.filename,
                }
                for m in materials_by_hw.get(hw.id, [])
            ],
            "submission": None if sub is None else {
                "id": sub.id, "status": sub.status, "comment": sub.comment,
                "submitted_at": sub.submitted_at,
                "attachments": [
                    {
                        "id": a.id, "kind": a.kind, "filename": a.filename,
                        "external_url": a.external_url, "download_url": a.download_url,
                    }
                    for a in sub.attachments
                ],
            },
            "grade_value": grade.value if grade else None,
            "grade_comment": grade.comment if grade else None,
        })
    return out


async def list_group_students_overview(
    db: AsyncSession, *, group_id: int, teacher_id: Optional[int] = None,
    category: Optional[str] = None, search: Optional[str] = None,
) -> list[dict]:
    """
    Class students with the number of unreviewed submissions (pending_review_count)
    and missing works (missing_count) - for teacher_id's assignments if provided,
    otherwise for all class assignments.
    """
    stu_stmt = (
        select(User.id, Profile.full_name)
        .join(Profile, Profile.user_id == User.id)
        .where(Profile.class_group_id == group_id)
    )
    if search:
        stu_stmt = stu_stmt.where(Profile.full_name.ilike(f"%{search}%"))
    stu_stmt = stu_stmt.order_by(Profile.full_name)
    students = (await db.execute(stu_stmt)).all()
    student_ids = [uid for uid, _ in students]

    hw_stmt = (
        select(Homework.id)
        .join(Lesson, Lesson.id == Homework.lesson_id)
        .where(Lesson.group_id == group_id)
    )
    if teacher_id is not None:
        hw_stmt = hw_stmt.where(Lesson.teacher_id == teacher_id)
    if category is not None:
        hw_stmt = hw_stmt.where(Homework.category == category)
    hw_ids = [r for (r,) in (await db.execute(hw_stmt)).all()]
    total_assignments = len(hw_ids)

    pending = {uid: 0 for uid in student_ids}
    submitted_hw_by_student: dict[int, set] = {uid: set() for uid in student_ids}
    if hw_ids:
        sub_stmt = select(HomeworkSubmission).where(HomeworkSubmission.homework_id.in_(hw_ids))
        for s in (await db.execute(sub_stmt)).scalars().all():
            if s.student_id not in submitted_hw_by_student:
                continue
            submitted_hw_by_student[s.student_id].add(s.homework_id)
            if s.status == SubmissionStatus.SUBMITTED:
                pending[s.student_id] += 1

    out = []
    for uid, name in students:
        submitted_count = len(submitted_hw_by_student.get(uid, ()))
        out.append({
            "student_id": uid,
            "full_name": name,
            "total_assignments": total_assignments,
            "pending_review_count": pending.get(uid, 0),
            "missing_count": max(total_assignments - submitted_count, 0),
        })
    return out


# ── Visibility lock ─────────────────────────────────────────────────────

async def get_visibility_lock(db: AsyncSession, student_id: int) -> Optional[HomeworkVisibilityLock]:
    stmt = select(HomeworkVisibilityLock).where(HomeworkVisibilityLock.student_id == student_id)
    return (await db.execute(stmt)).scalar_one_or_none()


async def set_visibility_lock(
    db: AsyncSession, *, student_id: int, level: VisibilityLockLevel,
    reason: Optional[str], set_by_id: int,
) -> HomeworkVisibilityLock:
    row = await get_visibility_lock(db, student_id)
    if row is None:
        row = HomeworkVisibilityLock(
            student_id=student_id, level=level, reason=reason, set_by_id=set_by_id,
        )
        db.add(row)
    else:
        row.level = level
        row.reason = reason
        row.set_by_id = set_by_id
    await db.commit()
    await db.refresh(row)
    return row