from math import ceil
from datetime import datetime

from fastapi import HTTPException, status
from sqlalchemy import String, asc, case, cast, desc, func, or_, select
from sqlalchemy.orm import Session, joinedload

from app.core.config import get_settings
from app.core.constants import CATEGORY_TAGS_MAP, format_tag_label
from app.core.time_utils import ensure_utc, format_event_time_display, utcnow
from app.models.category import Category
from app.models.engagement import (
    ACTIVE_SEAT_STATUSES,
    Registration,
    RegistrationStatus,
    SavedEvent,
)
from app.models.event import Event, EventStatus
from app.models.user import User, UserRole
from app.schemas.category import CategoryBrief, PaginationMeta, TagOptionResponse
from app.schemas.event import (
    EventCardResponse,
    EventDetailResponse,
    EventLinkResponse,
)
from app.schemas.user import OrganizerBrief, PastEventRecordResponse
from app.services.registrations import compute_waitlist_position


def build_pagination_meta(page: int, page_size: int, total: int) -> PaginationMeta:
    total_pages = ceil(total / page_size) if total > 0 else 0
    return PaginationMeta(
        page=page,
        page_size=page_size,
        total=total,
        total_pages=total_pages,
        has_next=page < total_pages,
        has_prev=page > 1 and total > 0,
    )


def _fetch_event_stats(
    db: Session,
    event_ids: list[int],
    current_user_id: int | None = None,
) -> dict[str, dict[int, object]]:
    if not event_ids:
        return {
            "active_counts": {},
            "waitlist_counts": {},
            "checked_in_counts": {},
            "saved_counts": {},
            "saved_by_me": {},
            "my_reg_status": {},
        }

    reg_rows = db.execute(
        select(
            Registration.event_id,
            func.sum(
                case((Registration.status.in_(ACTIVE_SEAT_STATUSES), 1), else_=0)
            ).label("active_count"),
            func.sum(
                case((Registration.status == RegistrationStatus.WAITLISTED, 1), else_=0)
            ).label("waitlist_count"),
            func.sum(
                case((Registration.status == RegistrationStatus.CHECKED_IN, 1), else_=0)
            ).label("checked_in_count"),
        )
        .where(Registration.event_id.in_(event_ids))
        .group_by(Registration.event_id)
    ).all()

    active_counts = {int(r.event_id): int(r.active_count or 0) for r in reg_rows}
    waitlist_counts = {int(r.event_id): int(r.waitlist_count or 0) for r in reg_rows}
    checked_in_counts = {int(r.event_id): int(r.checked_in_count or 0) for r in reg_rows}

    save_rows = db.execute(
        select(SavedEvent.event_id, func.count(SavedEvent.id).label("cnt"))
        .where(SavedEvent.event_id.in_(event_ids))
        .group_by(SavedEvent.event_id)
    ).all()
    saved_counts = {int(r.event_id): int(r.cnt or 0) for r in save_rows}

    saved_by_me: dict[int, bool] = {}
    my_reg_status: dict[int, RegistrationStatus] = {}
    if current_user_id is not None:
        my_saves = db.scalars(
            select(SavedEvent.event_id).where(
                SavedEvent.user_id == current_user_id,
                SavedEvent.event_id.in_(event_ids),
            )
        ).all()
        saved_by_me = {int(eid): True for eid in my_saves}

        my_regs = db.execute(
            select(Registration.event_id, Registration.status).where(
                Registration.user_id == current_user_id,
                Registration.event_id.in_(event_ids),
            )
        ).all()
        my_reg_status = {int(eid): st for eid, st in my_regs}

    return {
        "active_counts": active_counts,
        "waitlist_counts": waitlist_counts,
        "checked_in_counts": checked_in_counts,
        "saved_counts": saved_counts,
        "saved_by_me": saved_by_me,
        "my_reg_status": my_reg_status,
    }


def serialize_event_cards(
    db: Session,
    events: list[Event],
    current_user: User | None = None,
) -> list[EventCardResponse]:
    settings = get_settings()
    stats = _fetch_event_stats(
        db,
        [e.id for e in events],
        current_user.id if current_user else None,
    )
    cards: list[EventCardResponse] = []
    for event in events:
        reg_count = int(stats["active_counts"].get(event.id, 0))  # type: ignore[arg-type]
        wait_count = int(stats["waitlist_counts"].get(event.id, 0))  # type: ignore[arg-type]
        my_status = stats["my_reg_status"].get(event.id)  # type: ignore[assignment]
        spots_remaining = (
            max(event.capacity - reg_count, 0) if event.capacity is not None else None
        )
        is_full = event.capacity is not None and reg_count >= event.capacity
        cards.append(
            EventCardResponse(
                id=event.id,
                title=event.title,
                cover_image_url=event.cover_image_url,
                short_description=event.short_description,
                event_start_at=ensure_utc(event.event_start_at),  # type: ignore[arg-type]
                event_end_at=ensure_utc(event.event_end_at),
                event_time_display=format_event_time_display(
                    event.event_start_at,
                    event.event_end_at,
                    tz_name=settings.DISPLAY_TIMEZONE,
                ),
                category=CategoryBrief(slug=event.category.slug, name=event.category.name),
                venue=event.venue,
                organization_name=event.organization_name,
                tags=list(event.tags or []),
                registration_count=reg_count,
                waitlist_count=wait_count,
                capacity=event.capacity,
                spots_remaining=spots_remaining,
                is_full=is_full,
                is_saved=bool(stats["saved_by_me"].get(event.id, False)),
                is_registered=my_status in ACTIVE_SEAT_STATUSES,
                my_registration_status=my_status,  # type: ignore[arg-type]
                status=event.status,
                published_at=ensure_utc(event.published_at),
            )
        )
    return cards


def _build_tag_options(tags: list[str]) -> list[TagOptionResponse]:
    options: list[TagOptionResponse] = []
    for slug in tags:
        cats = [c for c, cat_tags in CATEGORY_TAGS_MAP.items() if slug in cat_tags]
        options.append(TagOptionResponse(slug=slug, label=format_tag_label(slug), categories=cats))
    return options


def serialize_event_detail(
    db: Session,
    event: Event,
    current_user: User | None = None,
) -> EventDetailResponse:
    card = serialize_event_cards(db, [event], current_user)[0]
    stats = _fetch_event_stats(db, [event.id], current_user.id if current_user else None)
    now = utcnow()

    my_ticket_code: str | None = None
    my_waitlist_position: int | None = None
    if current_user is not None:
        my_reg = db.scalar(
            select(Registration).where(
                Registration.event_id == event.id,
                Registration.user_id == current_user.id,
            )
        )
        if my_reg is not None and my_reg.status != RegistrationStatus.CANCELLED:
            my_ticket_code = my_reg.ticket_code
            my_waitlist_position = compute_waitlist_position(db, my_reg)

    effective_end = ensure_utc(event.event_end_at) or ensure_utc(event.event_start_at)
    deadline = ensure_utc(event.registration_deadline)
    is_open_time = (effective_end is None or now <= effective_end) and (
        deadline is None or now <= deadline
    )
    can_manage = current_user is not None and (
        current_user.role == UserRole.ADMIN or current_user.id == event.organizer_id
    )
    can_register = (
        event.status == EventStatus.PUBLISHED
        and is_open_time
        and not card.is_registered
        and card.my_registration_status != RegistrationStatus.WAITLISTED
        and (not card.is_full or event.waitlist_enabled)
    )

    return EventDetailResponse(
        **card.model_dump(),
        long_description=event.long_description,
        tag_options=_build_tag_options(list(event.tags or [])),
        links=[
            EventLinkResponse(id=ln.id, label=ln.label, url=ln.url, position=ln.position)
            for ln in event.links
        ],
        contact_email=event.contact_email,
        contact_phone=event.contact_phone,
        registration_deadline=deadline,
        waitlist_enabled=event.waitlist_enabled,
        organizer=OrganizerBrief(
            id=event.organizer.id,
            full_name=event.organizer.full_name,
            email=event.organizer.email,
            organization_name=event.organizer.organization_name,
        ),
        saved_count=int(stats["saved_counts"].get(event.id, 0)),  # type: ignore[arg-type]
        checked_in_count=int(stats["checked_in_counts"].get(event.id, 0)),  # type: ignore[arg-type]
        my_ticket_code=my_ticket_code,
        my_waitlist_position=my_waitlist_position,
        can_register=can_register,
        can_manage=can_manage,
        cancellation_reason=event.cancellation_reason,
        cancelled_at=ensure_utc(event.cancelled_at),
        created_at=ensure_utc(event.created_at),  # type: ignore[arg-type]
        updated_at=ensure_utc(event.updated_at),  # type: ignore[arg-type]
    )


def get_user_past_events(db: Session, user: User) -> list[PastEventRecordResponse]:
    """Return events the user participated in that have ended or been marked completed."""
    settings = get_settings()
    now = utcnow()
    regs = list(
        db.scalars(
            select(Registration)
            .join(Event, Event.id == Registration.event_id)
            .options(joinedload(Registration.event).joinedload(Event.category))
            .where(
                Registration.user_id == user.id,
                Registration.status.in_(ACTIVE_SEAT_STATUSES),
                or_(
                    Event.status == EventStatus.COMPLETED,
                    Event.event_end_at < now,
                    (Event.event_end_at.is_(None) & (Event.event_start_at < now)),
                ),
            )
            .order_by(desc(Event.event_start_at))
        ).unique().all()
    )

    records: list[PastEventRecordResponse] = []
    for reg in regs:
        ev = reg.event
        records.append(
            PastEventRecordResponse(
                event_id=ev.id,
                title=ev.title,
                cover_image_url=ev.cover_image_url,
                short_description=ev.short_description,
                event_start_at=ensure_utc(ev.event_start_at),  # type: ignore[arg-type]
                event_end_at=ensure_utc(ev.event_end_at),
                event_time_display=format_event_time_display(
                    ev.event_start_at,
                    ev.event_end_at,
                    tz_name=settings.DISPLAY_TIMEZONE,
                ),
                category=CategoryBrief(slug=ev.category.slug, name=ev.category.name),
                venue=ev.venue,
                organization_name=ev.organization_name,
                event_status=ev.status,
                registration_status=reg.status,
                ticket_code=reg.ticket_code,
                attended=reg.status == RegistrationStatus.CHECKED_IN,
                registered_at=ensure_utc(reg.registered_at),  # type: ignore[arg-type]
                checked_in_at=ensure_utc(reg.checked_in_at),
            )
        )
    return records


def get_event_or_404(db: Session, event_id: int) -> Event:
    event = db.scalars(
        select(Event)
        .options(
            joinedload(Event.category),
            joinedload(Event.organizer),
            joinedload(Event.links),
        )
        .where(Event.id == event_id)
    ).unique().first()
    if event is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Event not found.")
    return event


def get_category_by_slug_or_400(db: Session, slug: str) -> Category:
    category = db.scalar(select(Category).where(Category.slug == slug.strip().lower()))
    if category is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unknown category '{slug}'. Fetch valid categories from GET /api/v1/categories.",
        )
    return category


def assert_can_manage_event(user: User, event: Event) -> None:
    if user.role.value == "admin":
        return
    if event.organizer_id != user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You can only manage events created by you.",
        )


def query_events_paginated(
    db: Session,
    *,
    category_ids: list[int] | None = None,
    tags: list[str] | None = None,
    search: str | None = None,
    upcoming_only: bool = True,
    date_from: datetime | None = None,
    date_to: datetime | None = None,
    available_only: bool = False,
    sort: str = "popular",
    page: int = 1,
    page_size: int = 20,
    current_user: User | None = None,
) -> tuple[list[EventCardResponse], int]:
    now = utcnow()
    active_count_subq = (
        select(
            Registration.event_id.label("event_id"),
            func.count(Registration.id).label("active_count"),
        )
        .where(Registration.status.in_(ACTIVE_SEAT_STATUSES))
        .group_by(Registration.event_id)
        .subquery()
    )
    active_count_expr = func.coalesce(active_count_subq.c.active_count, 0)

    filters = [Event.status == EventStatus.PUBLISHED]
    if category_ids is not None:
        filters.append(Event.category_id.in_(category_ids))
    if tags:
        cleaned_tags = [t.strip().lower().replace(" ", "-") for t in tags if t.strip()]
        if cleaned_tags:
            tags_text = cast(Event.tags, String)
            filters.append(or_(*(tags_text.ilike(f'%"{tag}"%') for tag in cleaned_tags)))
    if upcoming_only:
        filters.append(
            or_(
                Event.event_end_at >= now,
                (Event.event_end_at.is_(None) & (Event.event_start_at >= now)),
            )
        )
    if date_from is not None:
        filters.append(Event.event_start_at >= ensure_utc(date_from))
    if date_to is not None:
        filters.append(Event.event_start_at <= ensure_utc(date_to))
    if search and search.strip():
        pattern = f"%{search.strip()}%"
        filters.append(
            or_(
                Event.title.ilike(pattern),
                Event.short_description.ilike(pattern),
                Event.long_description.ilike(pattern),
                Event.organization_name.ilike(pattern),
                Event.venue.ilike(pattern),
                cast(Event.tags, String).ilike(pattern),
            )
        )
    if available_only:
        filters.append(or_(Event.capacity.is_(None), active_count_expr < Event.capacity))

    count_stmt = (
        select(func.count(Event.id))
        .select_from(Event)
        .outerjoin(active_count_subq, active_count_subq.c.event_id == Event.id)
        .where(*filters)
    )
    total = int(db.scalar(count_stmt) or 0)

    stmt = (
        select(Event)
        .options(joinedload(Event.category))
        .outerjoin(active_count_subq, active_count_subq.c.event_id == Event.id)
        .where(*filters)
    )

    if sort == "soonest":
        stmt = stmt.order_by(asc(Event.event_start_at), desc(active_count_expr))
    elif sort == "newest":
        stmt = stmt.order_by(desc(Event.published_at), desc(Event.created_at))
    else:
        # Default / "popular": most registered events first, then soonest event start
        stmt = stmt.order_by(desc(active_count_expr), asc(Event.event_start_at))

    stmt = stmt.offset((page - 1) * page_size).limit(page_size)
    events = list(db.scalars(stmt).unique().all())
    return serialize_event_cards(db, events, current_user), total
