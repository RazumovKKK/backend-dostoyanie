"""Academic calendar endpoints: years & periods (admin writes, all read)."""

from datetime import date as date_cls
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import CurrentUser, require_admin_tier
from app.db.session import get_db
from app.schemas.academic import (
    YearCreate, YearUpdate, YearRead,
    PeriodCreate, PeriodUpdate, PeriodRead,
    NonWorkingDay,
)
from app.services import academic_service

router = APIRouter()


# ── Years ───────────────────────────────────────────────────────────

@router.get("/years", response_model=list[YearRead])
async def list_years(
    current_user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    return await academic_service.list_years(db)


@router.get("/years/current", response_model=YearRead | None)
async def current_year(
    current_user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    return await academic_service.get_current_year(db)


@router.post(
    "/years", response_model=YearRead, status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_admin_tier())],
)
async def create_year(
    payload: YearCreate,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    try:
        return await academic_service.create_year(db, **payload.model_dump())
    except ValueError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc))


@router.patch(
    "/years/{year_id}", response_model=YearRead,
    dependencies=[Depends(require_admin_tier())],
)
async def update_year(
    year_id: int,
    payload: YearUpdate,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    year = await academic_service.get_year(db, year_id)
    if year is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Учебный год не найден")
    return await academic_service.update_year(db, year, **payload.model_dump(exclude_unset=True))


@router.delete(
    "/years/{year_id}", status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[Depends(require_admin_tier())],
)
async def delete_year(
    year_id: int,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    year = await academic_service.get_year(db, year_id)
    if year is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Учебный год не найден")
    await academic_service.delete_year(db, year)


@router.post(
    "/years/{year_id}/regenerate-holidays",
    dependencies=[Depends(require_admin_tier())],
)
async def regenerate_holidays(
    year_id: int,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    year = await academic_service.get_year(db, year_id)
    if year is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Учебный год не найден")
    n = await academic_service.regenerate_holidays(db, year)
    return {"generated": n}


# ── Periods ─────────────────────────────────────────────────────────

@router.post(
    "/years/{year_id}/periods", response_model=PeriodRead, status_code=201,
    dependencies=[Depends(require_admin_tier())],
)
async def add_period(
    year_id: int,
    payload: PeriodCreate,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    year = await academic_service.get_year(db, year_id)
    if year is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Учебный год не найден")
    return await academic_service.add_period(db, year_id, **payload.model_dump())


@router.patch(
    "/periods/{period_id}", response_model=PeriodRead,
    dependencies=[Depends(require_admin_tier())],
)
async def update_period(
    period_id: int,
    payload: PeriodUpdate,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    p = await academic_service.get_period(db, period_id)
    if p is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Период не найден")
    return await academic_service.update_period(db, p, **payload.model_dump(exclude_unset=True))


@router.delete(
    "/periods/{period_id}", status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[Depends(require_admin_tier())],
)
async def delete_period(
    period_id: int,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    p = await academic_service.get_period(db, period_id)
    if p is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Период не найден")
    await academic_service.delete_period(db, p)


# ── Non-working days for the schedule ────────────────────────────────────

@router.get("/non-working-days", response_model=list[NonWorkingDay])
async def non_working_days(
    current_user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    range_start: date_cls = Query(...),
    range_end: date_cls = Query(...),
):
    return await academic_service.non_working_days_in_range(db, range_start, range_end)