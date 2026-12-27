from fastapi import APIRouter, Depends, Query
from sqlalchemy import desc, func, select
from sqlalchemy.orm import Session, joinedload

from app.api.deps import require_verified_organizer
from app.db.session import get_db
from app.models.engagement import ACTIVE_SEAT_STATUSES, Registration, RegistrationStatus, SavedEvent
from app.models.event import Event, EventStatus
from app.models.user import User
from app.schemas.event import EventCardResponse, OrganizerSummaryResponse
from app.services.events import serialize_event_cards

router = APIRouter(prefix="/organizer", tags=["Organizer Dashboard"])


@router.get("/events", response_model=list[EventCardResponse])
def list_my_organized_events(
    status_filter: EventStatus | None = Query(default=None, alias="status"),
    organizer: User = Depends(require_verified_organizer),
    db: Session = Depends(get_db),
) -> list[EventCardResponse]:
    stmt = (
        select(Event)
        .options(joinedload(Event.category))
        .where(Event.organizer_id == organizer.id)
        .order_by(desc(Event.updated_at), desc(Event.created_at))
    )
    if status_filter is not None:
        stmt = stmt.where(Event.status == status_filter)
    events = list(db.scalars(stmt).unique().all())
    return serialize_event_cards(db, events, organizer)


@router.get("/summary", response_model=OrganizerSummaryResponse)
def get_organizer_summary(
    organizer: User = Depends(require_verified_organizer),
    db: Session = Depends(get_db),
) -> OrganizerSummaryResponse:
    events = list(
        db.scalars(select(Event).where(Event.organizer_id == organizer.id)).all()
    )
    event_ids = [e.id for e in events]

    counts_by_status = {st: 0 for st in EventStatus}
    for e in events:
        counts_by_status[e.status] += 1

    total_active = 0
    total_waitlisted = 0
    total_checked_in = 0
    total_saves = 0

    if event_ids:
        total_active = int(
            db.scalar(
                select(func.count(Registration.id)).where(
                    Registration.event_id.in_(event_ids),
                    Registration.status.in_(ACTIVE_SEAT_STATUSES),
                )
            )
            or 0
        )
        total_waitlisted = int(
            db.scalar(
                select(func.count(Registration.id)).where(
                    Registration.event_id.in_(event_ids),
                    Registration.status == RegistrationStatus.WAITLISTED,
                )
            )
            or 0
        )
        total_checked_in = int(
            db.scalar(
                select(func.count(Registration.id)).where(
                    Registration.event_id.in_(event_ids),
                    Registration.status == RegistrationStatus.CHECKED_IN,
                )
            )
            or 0
        )
        total_saves = int(
            db.scalar(
                select(func.count(SavedEvent.id)).where(SavedEvent.event_id.in_(event_ids))
            )
            or 0
        )

    check_in_rate = round((total_checked_in / total_active) * 100, 1) if total_active > 0 else 0.0
    return OrganizerSummaryResponse(
        total_events=len(events),
        draft_events=counts_by_status[EventStatus.DRAFT],
        published_events=counts_by_status[EventStatus.PUBLISHED],
        cancelled_events=counts_by_status[EventStatus.CANCELLED],
        completed_events=counts_by_status[EventStatus.COMPLETED],
        total_active_registrations=total_active,
        total_waitlisted=total_waitlisted,
        total_checked_in=total_checked_in,
        total_saves=total_saves,
        check_in_rate_percent=check_in_rate,
    )
