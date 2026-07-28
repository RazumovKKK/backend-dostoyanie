"""Academic calendar service: years, periods, auto public holidays."""

from datetime import date
from typing import Optional

from sqlalchemy import delete, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models import AcademicYear, AcademicPeriod
from app.models.academic import PeriodType


# Fixed Russian public (non-working) holidays: (month, day, name).
# New Year holidays Jan 1-8 are expanded into a range separately.
RU_FIXED_HOLIDAYS = [
    (1, 1, "Новогодние каникулы"),   # Jan 1-8 - a range, see below
    (2, 23, "День защитника Отечества"),
    (3, 8, "Международный женский день"),
    (5, 1, "Праздник Весны и Труда"),
    (5, 9, "День Победы"),
    (6, 12, "День России"),
    (11, 4, "День народного единства"),
]


# ── Years ───────────────────────────────────────────────────────────

async def list_years(db: AsyncSession) -> list[AcademicYear]:
    stmt = (
        select(AcademicYear)
        .options(selectinload(AcademicYear.periods))
        .order_by(AcademicYear.starts_on.desc())
    )
    return list((await db.execute(stmt)).scalars().unique().all())


async def get_year(db: AsyncSession, year_id: int) -> Optional[AcademicYear]:
    stmt = (
        select(AcademicYear)
        .where(AcademicYear.id == year_id)
        .options(selectinload(AcademicYear.periods))
    )
    return (await db.execute(stmt)).scalar_one_or_none()


async def get_current_year(db: AsyncSession) -> Optional[AcademicYear]:
    stmt = (
        select(AcademicYear)
        .where(AcademicYear.is_current.is_(True))
        .options(selectinload(AcademicYear.periods))
    )
    return (await db.execute(stmt)).scalar_one_or_none()


async def create_year(db: AsyncSession, **fields) -> AcademicYear:
    make_current = fields.get("is_current", False)
    year = AcademicYear(**fields)
    db.add(year)
    try:
        await db.flush()
    except IntegrityError as exc:
        await db.rollback()
        raise ValueError("Учебный год с такой меткой уже существует.") from exc

    if make_current:
        await _unset_other_current(db, keep_id=year.id)

    # auto-generate holidays for this academic year
    await _generate_holidays(db, year)

    await db.commit()
    return await get_year(db, year.id)


async def update_year(db: AsyncSession, year: AcademicYear, **fields) -> AcademicYear:
    for k, v in fields.items():
        if v is not None:
            setattr(year, k, v)
    if fields.get("is_current"):
        await _unset_other_current(db, keep_id=year.id)
    await db.commit()
    return await get_year(db, year.id)


async def delete_year(db: AsyncSession, year: AcademicYear) -> None:
    await db.delete(year)
    await db.commit()


async def _unset_other_current(db: AsyncSession, *, keep_id: int) -> None:
    await db.execute(
        update(AcademicYear)
        .where(AcademicYear.id != keep_id)
        .values(is_current=False)
    )


# ── Periods (quarters / breaks / holidays) ───────────────────────

async def add_period(db: AsyncSession, year_id: int, **fields) -> AcademicPeriod:
    p = AcademicPeriod(year_id=year_id, **fields)
    db.add(p)
    await db.commit()
    await db.refresh(p)
    # quarters changed -> regenerate auto breaks and holidays
    if p.kind == PeriodType.QUARTER:
        await regenerate_auto_periods(db, year_id)
        await db.refresh(p)   # the commit inside regenerate expired the object
    return p


async def update_period(db: AsyncSession, period: AcademicPeriod, **fields) -> AcademicPeriod:
    for k, v in fields.items():
        if v is not None:
            setattr(period, k, v)
    # admin edited an auto break/holiday -> mark it manual so
    # it is not overwritten by the next auto-generation.
    if period.kind in (PeriodType.VACATION, PeriodType.HOLIDAY):
        period.is_auto = False
    year_id, is_quarter = period.year_id, period.kind == PeriodType.QUARTER
    await db.commit()
    await db.refresh(period)
    if is_quarter:
        await regenerate_auto_periods(db, year_id)
        await db.refresh(period)
    return period


async def delete_period(db: AsyncSession, period: AcademicPeriod) -> None:
    year_id, is_quarter = period.year_id, period.kind == PeriodType.QUARTER
    await db.delete(period)
    await db.commit()
    if is_quarter:
        await regenerate_auto_periods(db, year_id)


async def get_period(db: AsyncSession, period_id: int) -> Optional[AcademicPeriod]:
    return await db.get(AcademicPeriod, period_id)


# ── Auto-generation of holidays ───────────────────────────────────────

async def _load_periods(db: AsyncSession, year_id: int) -> list[AcademicPeriod]:
    """Explicit async loading of a year's periods (not a lazy relationship -
    otherwise MissingGreenlet when accessing year.periods on a freshly created year)."""
    return list((await db.execute(
        select(AcademicPeriod).where(AcademicPeriod.year_id == year_id)
    )).scalars().all())


async def _generate_holidays(db: AsyncSession, year: AcademicYear) -> None:
    """
    Creates holidays (is_auto=True) from fixed Russian dates that fall within the
    academic year range. Moved days off are NOT computed - an admin adds them
    manually (option A). New Year holidays Jan 1-8 form a single range.
    """
    periods = await _load_periods(db, year.id)
    # range - the year OR the span of quarters (if the year is narrower than the quarters)
    span_start, span_end = year.starts_on, year.ends_on
    quarters = [p for p in periods if p.kind == PeriodType.QUARTER]
    if quarters:
        span_start = min(span_start, min(q.starts_on for q in quarters))
        span_end = max(span_end, max(q.ends_on for q in quarters))

    def in_range(d: date) -> bool:
        return span_start <= d <= span_end

    # manual (edited) holidays - do not duplicate their dates
    manual = [p for p in periods if p.kind == PeriodType.HOLIDAY and not p.is_auto]

    def covered(start: date, end: date) -> bool:
        return any(not (m.ends_on < start or m.starts_on > end) for m in manual)

    # iterate over every calendar year the academic year may span
    years_to_check = set(range(span_start.year, span_end.year + 1))

    for cal_year in years_to_check:
        for (mo, day, title) in RU_FIXED_HOLIDAYS:
            if mo == 1 and day == 1:
                # New Year holidays Jan 1-8 as a range
                start = date(cal_year, 1, 1)
                end = date(cal_year, 1, 8)
                if (in_range(start) or in_range(end)) and not covered(start, end):
                    db.add(AcademicPeriod(
                        year_id=year.id, kind=PeriodType.HOLIDAY, title=title,
                        starts_on=start, ends_on=end, is_auto=True,
                    ))
                continue
            try:
                d = date(cal_year, mo, day)
            except ValueError:
                continue
            if in_range(d) and not covered(d, d):
                db.add(AcademicPeriod(
                    year_id=year.id, kind=PeriodType.HOLIDAY, title=title,
                    starts_on=d, ends_on=d, is_auto=True,
                ))
    # the caller create_year performs the commit


_VACATION_TITLES = ["Осенние каникулы", "Зимние каникулы", "Весенние каникулы"]


async def _generate_vacations(db: AsyncSession, year: AcademicYear) -> None:
    """
    Breaks (is_auto=True) in the gaps between quarters, plus a summer break after
    the last quarter. The summer break ends at the start of the next academic
    year, or on Sep 1 of next year if none is set. Manual breaks are left alone.
    """
    from datetime import timedelta

    periods = await _load_periods(db, year.id)
    quarters = sorted(
        [p for p in periods if p.kind == PeriodType.QUARTER],
        key=lambda p: p.starts_on,
    )
    if not quarters:
        return

    # manual (edited) breaks - do not overlap their intervals
    manual = [p for p in periods if p.kind == PeriodType.VACATION and not p.is_auto]

    def covered(start: date, end: date) -> bool:
        return any(not (m.ends_on < start or m.starts_on > end) for m in manual)

    # between quarters
    for i in range(len(quarters) - 1):
        start = quarters[i].ends_on + timedelta(days=1)
        end = quarters[i + 1].starts_on - timedelta(days=1)
        if start <= end and not covered(start, end):
            db.add(AcademicPeriod(
                year_id=year.id, kind=PeriodType.VACATION,
                title=_VACATION_TITLES[i] if i < len(_VACATION_TITLES) else "Каникулы",
                starts_on=start, ends_on=end, is_auto=True,
            ))

    # summer - after the last quarter
    last = quarters[-1]
    summer_start = last.ends_on + timedelta(days=1)
    next_year = (await db.execute(
        select(AcademicYear)
        .where(AcademicYear.starts_on > last.ends_on)
        .order_by(AcademicYear.starts_on)
        .limit(1)
    )).scalar_one_or_none()
    if next_year is not None:
        summer_end = next_year.starts_on
    else:
        sep1 = date(last.ends_on.year, 9, 1)
        if last.ends_on >= sep1:
            sep1 = date(last.ends_on.year + 1, 9, 1)
        summer_end = sep1
    if summer_start <= summer_end and not covered(summer_start, summer_end):
        db.add(AcademicPeriod(
            year_id=year.id, kind=PeriodType.VACATION, title="Летние каникулы",
            starts_on=summer_start, ends_on=summer_end, is_auto=True,
        ))


async def regenerate_auto_periods(db: AsyncSession, year_id: int) -> int:
    """
    Regenerate auto holidays AND auto breaks (e.g. when quarters or year dates
    change). Manual periods are left untouched. Returns the number of auto periods.
    """
    year = await get_year(db, year_id)
    if year is None:
        return 0
    await db.execute(
        delete(AcademicPeriod).where(
            AcademicPeriod.year_id == year.id,
            AcademicPeriod.kind.in_([PeriodType.HOLIDAY, PeriodType.VACATION]),
            AcademicPeriod.is_auto.is_(True),
        )
    )
    await _generate_holidays(db, year)
    await _generate_vacations(db, year)
    await db.commit()
    fresh = await get_year(db, year.id)
    return sum(1 for p in fresh.periods if p.is_auto and p.kind in (PeriodType.HOLIDAY, PeriodType.VACATION))


async def regenerate_holidays(db: AsyncSession, year: AcademicYear) -> int:
    """The "regenerate" button: refreshes both holidays and breaks."""
    return await regenerate_auto_periods(db, year.id)


# ── Non-working days for the schedule ────────────────────────────────────

async def non_working_days_in_range(
    db: AsyncSession, range_start: date, range_end: date
) -> list[dict]:
    """
    Expands the current academic year's breaks and holidays into a flat list of
    days within [range_start, range_end] - for highlighting in the schedule.
    """
    year = await get_current_year(db)
    if year is None:
        return []

    from datetime import timedelta
    out: list[dict] = []
    for p in year.periods:
        if p.kind == PeriodType.QUARTER:
            continue
        # intersection of the period with the requested range
        lo = max(p.starts_on, range_start)
        hi = min(p.ends_on, range_end)
        d = lo
        while d <= hi:
            out.append({"date": d, "kind": p.kind, "title": p.title})
            d += timedelta(days=1)
    return out