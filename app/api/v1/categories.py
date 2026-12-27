from fastapi import APIRouter, Depends, Query
from sqlalchemy import asc, func, or_, select
from sqlalchemy.orm import Session

from app.core.constants import ALL_PREDEFINED_TAGS, CATEGORY_TAGS_MAP, format_tag_label
from app.core.time_utils import utcnow
from app.db.session import get_db
from app.models.category import Category
from app.models.event import Event, EventStatus
from app.schemas.category import CategoryResponse, TagOptionResponse

router = APIRouter(tags=["Categories, Sub-Tabs & Predefined Tags"])


def _tags_for_category(slug: str) -> list[TagOptionResponse]:
    return [
        TagOptionResponse(
            slug=tag,
            label=format_tag_label(tag),
            categories=[c for c, tags in CATEGORY_TAGS_MAP.items() if tag in tags],
        )
        for tag in CATEGORY_TAGS_MAP.get(slug, [])
    ]


@router.get("/categories", response_model=list[CategoryResponse])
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
            suggested_tags=_tags_for_category(cat.slug),
        )
        for cat, cnt in rows
    ]


@router.get("/tags", response_model=list[TagOptionResponse])
def list_predefined_tags(
    category: str | None = Query(
        default=None,
        description="Optional sub-tab slug ('workshop', 'hackathon', 'technical', 'finance', 'others').",
    ),
) -> list[TagOptionResponse]:
    """Return predefined tags used for event creation and keyword search filtering."""
    if category is not None and category.strip():
        slug = category.strip().lower()
        return _tags_for_category(slug)

    return [
        TagOptionResponse(
            slug=tag,
            label=format_tag_label(tag),
            categories=[c for c, tags in CATEGORY_TAGS_MAP.items() if tag in tags],
        )
        for tag in ALL_PREDEFINED_TAGS
    ]
