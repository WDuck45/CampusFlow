from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, File, HTTPException, Query, Response, UploadFile, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, get_optional_user, require_verified_organizer
from app.core.time_utils import ensure_utc, utcnow
from app.db.session import get_db
from app.models.engagement import SavedEvent
from app.models.event import Event, EventLink, EventStatus
from app.models.user import User, UserRole
from app.schemas.category import CategoryBrief, MessageResponse
from app.schemas.event import (
    EventCancelRequest,
    EventCreateRequest,
    EventDetailResponse,
    EventLinkInput,
    EventLinkResponse,
    EventUpdateRequest,
    ForYouFeedResponse,
    PaginatedEventsResponse,
)
from app.services.events import (
    assert_can_manage_event,
    build_pagination_meta,
    get_category_by_slug_or_400,
    get_event_or_404,
    query_events_paginated,
    serialize_event_detail,
)
from app.services.uploads import remove_local_upload, save_cover_image

router = APIRouter(prefix="/events", tags=["Events & Discovery"])


@router.get("/for-you", response_model=ForYouFeedResponse)
def get_for_you_feed(
    upcoming_only: bool = Query(default=True),
    fallback_to_popular: bool = Query(
        default=True,
        description="If no events match the user's selected categories, fall back to popular campus events.",
    ),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ForYouFeedResponse:
    """Personalized recommendation feed ranked by most registered events first."""
    matched_categories = sorted(
        [
            CategoryBrief(slug=ui.category.slug, name=ui.category.name)
            for ui in current_user.interests
            if ui.category is not None
        ],
        key=lambda c: c.name.lower(),
    )
    interest_ids = [ui.category_id for ui in current_user.interests]

    if not interest_ids:
        if not fallback_to_popular:
            return ForYouFeedResponse(
                items=[],
                meta=build_pagination_meta(page, page_size, 0),
                matched_categories=[],
                fallback_used=False,
                message="Select interest categories in your profile to personalize your For You feed.",
            )
        items, total = query_events_paginated(
            db,
            upcoming_only=upcoming_only,
            sort="popular",
            page=page,
            page_size=page_size,
            current_user=current_user,
        )
        return ForYouFeedResponse(
            items=items,
            meta=build_pagination_meta(page, page_size, total),
            matched_categories=[],
            fallback_used=True,
            message="No categories selected yet; showing most registered events across campus.",
        )

    items, total = query_events_paginated(
        db,
        category_ids=interest_ids,
        upcoming_only=upcoming_only,
        sort="popular",
        page=page,
        page_size=page_size,
        current_user=current_user,
    )

    fallback_used = False
    message: str | None = None
    if total == 0 and fallback_to_popular:
        fallback_used = True
        message = (
            "No published events currently match your selected interests; "
            "showing popular campus events instead."
        )
        items, total = query_events_paginated(
            db,
            upcoming_only=upcoming_only,
            sort="popular",
            page=page,
            page_size=page_size,
            current_user=current_user,
        )

    return ForYouFeedResponse(
        items=items,
        meta=build_pagination_meta(page, page_size, total),
        matched_categories=matched_categories,
        fallback_used=fallback_used,
        message=message,
    )


@router.get("", response_model=PaginatedEventsResponse)
def list_events(
    category: str | None = Query(
        default=None,
        description="Filter by sub-tab slug: 'workshop', 'hackathon', 'technical', 'finance', 'others'.",
    ),
    tag: str | None = Query(
        default=None,
        description="Filter by a single predefined tag (e.g. 'python', 'fintech').",
    ),
    tags: list[str] | None = Query(
        default=None,
        description="Filter by one or more predefined tags (matches events containing any selected tag).",
    ),
    q: str | None = Query(
        default=None,
        max_length=120,
        description="Search title, descriptions, tags, club, or venue.",
    ),
    upcoming_only: bool = Query(default=True),
    date_from: datetime | None = Query(default=None),
    date_to: datetime | None = Query(default=None),
    available_only: bool = Query(default=False),
    sort: Literal["popular", "soonest", "newest"] = Query(default="popular"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    current_user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> PaginatedEventsResponse:
    category_ids: list[int] | None = None
    if category is not None and category.strip():
        cat = get_category_by_slug_or_400(db, category)
        category_ids = [cat.id]

    selected_tags: list[str] = []
    if tag and tag.strip():
        selected_tags.append(tag.strip())
    if tags:
        for raw in tags:
            selected_tags.extend(part.strip() for part in raw.split(",") if part.strip())

    items, total = query_events_paginated(
        db,
        category_ids=category_ids,
        tags=selected_tags or None,
        search=q,
        upcoming_only=upcoming_only,
        date_from=date_from,
        date_to=date_to,
        available_only=available_only,
        sort=sort,
        page=page,
        page_size=page_size,
        current_user=current_user,
    )
    return PaginatedEventsResponse(
        items=items,
        meta=build_pagination_meta(page, page_size, total),
    )


@router.post("", response_model=EventDetailResponse, status_code=status.HTTP_201_CREATED)
def create_event(
    payload: EventCreateRequest,
    organizer: User = Depends(require_verified_organizer),
    db: Session = Depends(get_db),
) -> EventDetailResponse:
    category = get_category_by_slug_or_400(db, payload.category_slug)
    event_status = EventStatus.PUBLISHED if payload.publish_now else EventStatus.DRAFT
    published_at = utcnow() if payload.publish_now else None

    event = Event(
        organizer_id=organizer.id,
        category_id=category.id,
        title=payload.title,
        short_description=payload.short_description,
        long_description=payload.long_description,
        event_start_at=payload.event_start_at,
        event_end_at=payload.event_end_at,
        registration_deadline=payload.registration_deadline,
        cover_image_url=payload.cover_image_url,
        venue=payload.venue,
        organization_name=payload.organization_name or organizer.organization_name,
        contact_email=payload.contact_email,
        contact_phone=payload.contact_phone,
        tags=payload.tags,
        capacity=payload.capacity,
        waitlist_enabled=payload.waitlist_enabled,
        status=event_status,
        published_at=published_at,
    )
    db.add(event)
    db.flush()

    for idx, link in enumerate(payload.links):
        db.add(
            EventLink(
                event_id=event.id,
                label=link.label,
                url=link.url,
                position=idx,
            )
        )

    db.commit()
    hydrated = get_event_or_404(db, event.id)
    return serialize_event_detail(db, hydrated, organizer)


@router.get("/{event_id}", response_model=EventDetailResponse)
def get_event_detail(
    event_id: int,
    current_user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> EventDetailResponse:
    event = get_event_or_404(db, event_id)
    if event.status == EventStatus.DRAFT:
        is_owner_or_admin = current_user is not None and (
            current_user.id == event.organizer_id or current_user.role == UserRole.ADMIN
        )
        if not is_owner_or_admin:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Event not found.",
            )
    return serialize_event_detail(db, event, current_user)


@router.patch("/{event_id}", response_model=EventDetailResponse)
def update_event(
    event_id: int,
    payload: EventUpdateRequest,
    organizer: User = Depends(require_verified_organizer),
    db: Session = Depends(get_db),
) -> EventDetailResponse:
    event = get_event_or_404(db, event_id)
    assert_can_manage_event(organizer, event)

    data = payload.model_dump(exclude_unset=True)
    if "category_slug" in data and data["category_slug"] is not None:
        category = get_category_by_slug_or_400(db, data.pop("category_slug"))
        event.category_id = category.id
    else:
        data.pop("category_slug", None)

    links_payload = data.pop("links", None)
    for field in ("event_start_at", "event_end_at", "registration_deadline"):
        if field in data and data[field] is not None:
            data[field] = ensure_utc(data[field])

    for field, value in data.items():
        setattr(event, field, value)

    start = ensure_utc(event.event_start_at)
    end = ensure_utc(event.event_end_at)
    deadline = ensure_utc(event.registration_deadline)
    if end is not None and start is not None and end <= start:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="event_end_at must be after event_start_at.",
        )
    if deadline is not None and start is not None and deadline > start:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="registration_deadline must be on or before event_start_at.",
        )
    if event.status == EventStatus.PUBLISHED and not (event.contact_email or event.contact_phone):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Published events must keep at least one contact detail (email or phone).",
        )

    if links_payload is not None:
        event.links.clear()
        db.flush()
        for idx, link_data in enumerate(links_payload):
            event.links.append(
                EventLink(
                    label=link_data["label"],
                    url=link_data["url"],
                    position=idx,
                )
            )

    db.commit()
    hydrated = get_event_or_404(db, event.id)
    return serialize_event_detail(db, hydrated, organizer)


@router.post("/{event_id}/cover", response_model=EventDetailResponse)
async def upload_event_cover(
    event_id: int,
    file: UploadFile = File(...),
    organizer: User = Depends(require_verified_organizer),
    db: Session = Depends(get_db),
) -> EventDetailResponse:
    event = get_event_or_404(db, event_id)
    assert_can_manage_event(organizer, event)

    old_url = event.cover_image_url
    new_url = await save_cover_image(file)
    event.cover_image_url = new_url
    db.commit()
    remove_local_upload(old_url)

    hydrated = get_event_or_404(db, event.id)
    return serialize_event_detail(db, hydrated, organizer)


@router.post(
    "/{event_id}/links",
    response_model=EventLinkResponse,
    status_code=status.HTTP_201_CREATED,
)
def add_event_link(
    event_id: int,
    payload: EventLinkInput,
    organizer: User = Depends(require_verified_organizer),
    db: Session = Depends(get_db),
) -> EventLinkResponse:
    event = get_event_or_404(db, event_id)
    assert_can_manage_event(organizer, event)
    next_position = max((ln.position for ln in event.links), default=-1) + 1
    link = EventLink(
        event_id=event.id,
        label=payload.label,
        url=payload.url,
        position=next_position,
    )
    db.add(link)
    db.commit()
    db.refresh(link)
    return EventLinkResponse.model_validate(link)


@router.delete("/{event_id}/links/{link_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_event_link(
    event_id: int,
    link_id: int,
    organizer: User = Depends(require_verified_organizer),
    db: Session = Depends(get_db),
) -> Response:
    event = get_event_or_404(db, event_id)
    assert_can_manage_event(organizer, event)
    link = db.scalar(
        select(EventLink).where(EventLink.id == link_id, EventLink.event_id == event_id)
    )
    if link is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Link not found.")
    db.delete(link)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/{event_id}/publish", response_model=EventDetailResponse)
def publish_event(
    event_id: int,
    organizer: User = Depends(require_verified_organizer),
    db: Session = Depends(get_db),
) -> EventDetailResponse:
    event = get_event_or_404(db, event_id)
    assert_can_manage_event(organizer, event)

    if event.status == EventStatus.PUBLISHED:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Event is already published.",
        )
    if event.status == EventStatus.CANCELLED:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Cancelled events cannot be republished.",
        )
    if not (event.contact_email or event.contact_phone):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Add at least one contact detail (contact_email or contact_phone) before publishing.",
        )

    event.status = EventStatus.PUBLISHED
    event.published_at = utcnow()
    db.commit()
    hydrated = get_event_or_404(db, event.id)
    return serialize_event_detail(db, hydrated, organizer)


@router.post("/{event_id}/cancel", response_model=EventDetailResponse)
def cancel_event(
    event_id: int,
    payload: EventCancelRequest,
    organizer: User = Depends(require_verified_organizer),
    db: Session = Depends(get_db),
) -> EventDetailResponse:
    event = get_event_or_404(db, event_id)
    assert_can_manage_event(organizer, event)

    if event.status == EventStatus.CANCELLED:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Event is already cancelled.",
        )
    event.status = EventStatus.CANCELLED
    event.cancelled_at = utcnow()
    event.cancellation_reason = payload.reason.strip() if payload.reason else None
    db.commit()
    hydrated = get_event_or_404(db, event.id)
    return serialize_event_detail(db, hydrated, organizer)


@router.post("/{event_id}/complete", response_model=EventDetailResponse)
def complete_event(
    event_id: int,
    organizer: User = Depends(require_verified_organizer),
    db: Session = Depends(get_db),
) -> EventDetailResponse:
    event = get_event_or_404(db, event_id)
    assert_can_manage_event(organizer, event)
    if event.status != EventStatus.PUBLISHED:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Only published events can be marked as completed.",
        )
    event.status = EventStatus.COMPLETED
    db.commit()
    hydrated = get_event_or_404(db, event.id)
    return serialize_event_detail(db, hydrated, organizer)


@router.delete("/{event_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_event(
    event_id: int,
    organizer: User = Depends(require_verified_organizer),
    db: Session = Depends(get_db),
) -> Response:
    event = get_event_or_404(db, event_id)
    assert_can_manage_event(organizer, event)
    if event.status != EventStatus.DRAFT and organizer.role != UserRole.ADMIN:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Only draft events can be deleted. Cancel published events to preserve participant history.",
        )
    cover = event.cover_image_url
    db.delete(event)
    db.commit()
    remove_local_upload(cover)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/{event_id}/save", response_model=MessageResponse)
def save_event(
    event_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> MessageResponse:
    event = get_event_or_404(db, event_id)
    if event.status == EventStatus.DRAFT:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Draft events cannot be saved.",
        )
    existing = db.scalar(
        select(SavedEvent).where(
            SavedEvent.user_id == current_user.id,
            SavedEvent.event_id == event_id,
        )
    )
    if existing is None:
        db.add(SavedEvent(user_id=current_user.id, event_id=event_id))
        db.commit()
        return MessageResponse(message="Event saved.")
    return MessageResponse(message="Event already saved.")


@router.delete("/{event_id}/save", response_model=MessageResponse)
def unsave_event(
    event_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> MessageResponse:
    existing = db.scalar(
        select(SavedEvent).where(
            SavedEvent.user_id == current_user.id,
            SavedEvent.event_id == event_id,
        )
    )
    if existing is not None:
        db.delete(existing)
        db.commit()
        return MessageResponse(message="Event removed from saved list.")
    return MessageResponse(message="Event was not in saved list.")
