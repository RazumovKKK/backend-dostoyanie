"""Curriculum topics service: CRUD + tree assembly."""

from typing import Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import CurriculumTopic


async def list_flat(db: AsyncSession, *, subject_id: int, quarter_id: int) -> list[CurriculumTopic]:
    stmt = (
        select(CurriculumTopic)
        .where(
            CurriculumTopic.subject_id == subject_id,
            CurriculumTopic.quarter_id == quarter_id,
        )
        .order_by(CurriculumTopic.position, CurriculumTopic.id)
    )
    return list((await db.execute(stmt)).scalars().all())


def build_tree(nodes: list[CurriculumTopic]) -> list[dict]:
    """Assembles a flat list into a tree (list of root dicts with children)."""
    by_id: dict[int, dict] = {}
    for n in nodes:
        by_id[n.id] = {
            "id": n.id, "subject_id": n.subject_id, "quarter_id": n.quarter_id,
            "parent_id": n.parent_id, "title": n.title, "note": n.note,
            "position": n.position, "materials": n.materials or [], "children": [],
        }
    roots: list[dict] = []
    for n in nodes:
        d = by_id[n.id]
        if n.parent_id and n.parent_id in by_id:
            by_id[n.parent_id]["children"].append(d)
        else:
            roots.append(d)
    # children are already ordered by position via the query, but be safe
    def sort_rec(items):
        items.sort(key=lambda x: (x["position"], x["id"]))
        for it in items:
            sort_rec(it["children"])
    sort_rec(roots)
    return roots


async def get_tree(db: AsyncSession, *, subject_id: int, quarter_id: int) -> list[dict]:
    flat = await list_flat(db, subject_id=subject_id, quarter_id=quarter_id)
    return build_tree(flat)


async def get_topic(db: AsyncSession, topic_id: int) -> Optional[CurriculumTopic]:
    return await db.get(CurriculumTopic, topic_id)


async def create_topic(db: AsyncSession, **fields) -> CurriculumTopic:
    t = CurriculumTopic(**fields)
    db.add(t)
    await db.commit()
    await db.refresh(t)
    return t


async def update_topic(db: AsyncSession, topic: CurriculumTopic, **fields) -> CurriculumTopic:
    for k, v in fields.items():
        # parent_id may legitimately be set to None - allow an explicit None
        if k == "parent_id":
            setattr(topic, k, v)
        elif v is not None:
            setattr(topic, k, v)
    await db.commit()
    await db.refresh(topic)
    return topic


async def delete_topic(db: AsyncSession, topic: CurriculumTopic) -> None:
    # children are removed by cascade (ondelete CASCADE + cascade orphan)
    await db.delete(topic)
    await db.commit()