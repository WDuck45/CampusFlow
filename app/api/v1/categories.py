from fastapi import APIRouter, Depends
from sqlalchemy import asc, func, or_, select
from sqlalchemy.orm import Session

from app.core.time_utils import utcnow
from app.db.session import get_db
from app.models.category import Category
from app.models.event import Event, EventStatus
from app.schemas.category import CategoryResponse

router = APIRouter(prefix="/categories", tags=["Categories & Tabs"])


@router.get("", response_model=list[CategoryResponse])
def list_categories(db: Session = Depends(get_db)) -> list[CategoryResponse]:
    now = utcnow()
    count_subq = (
        select(
            Event.category_id.label("category_id"),
            func.count(Event.id).label("upcoming_count"),
        )
        .where(
            Event.status == EventStatus.PUBLISHED,
            or_(
                Event.event_end_at >= now,
                (Event.event_end_at.is_(None) & (Event.event_start_at >= now)),
            ),
        )
        .group_by(Event.category_id)
        .subquery()
    )

    rows = db.execute(
        select(
            Category,
            func.coalesce(count_subq.c.upcoming_count, 0).label("upcoming_count"),
        )
        .outerjoin(count_subq, count_subq.c.category_id == Category.id)
        .order_by(asc(Category.display_order), asc(Category.name))
    ).all()

    return [
        CategoryResponse(
            id=cat.id,
            slug=cat.slug,
            name=cat.name,
            description=cat.description,
            display_order=cat.display_order,
            upcoming_event_count=int(cnt or 0),
        )
        for cat, cnt in rows
    ]
