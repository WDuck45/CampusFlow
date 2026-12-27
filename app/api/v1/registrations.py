from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import StreamingResponse
from sqlalchemy import asc, func, or_, select
from sqlalchemy.orm import Session, joinedload

from app.api.deps import get_current_user, require_verified_organizer
from app.core.time_utils import ensure_utc
from app.db.session import get_db
from app.models.engagement import Registration, RegistrationStatus
from app.models.user import User
from app.schemas.registration import (
    CancelRegistrationResponse,
    CheckInByCodeRequest,
    PaginatedParticipantsResponse,
    ParticipantResponse,
    ParticipantUserBrief,
    RegisterForEventRequest,
    RegistrationResponse,
)
from app.services.events import assert_can_manage_event, build_pagination_meta, get_event_or_404
from app.services.registrations import (
    build_participants_csv,
    cancel_registration,
    check_in_registration,
    compute_waitlist_position,
    get_registration_counts,
    register_user_for_event,
)

router = APIRouter(prefix="/events", tags=["Registrations & Participants"])


def _to_registration_response(db: Session, reg: Registration) -> RegistrationResponse:
    return RegistrationResponse(
        id=reg.id,
        event_id=reg.event_id,
        user_id=reg.user_id,
        status=reg.status,
        ticket_code=reg.ticket_code,
        note=reg.note,
        waitlist_position=compute_waitlist_position(db, reg),
        registered_at=ensure_utc(reg.registered_at),  # type: ignore[arg-type]
        promoted_from_waitlist_at=ensure_utc(reg.promoted_from_waitlist_at),
        checked_in_at=ensure_utc(reg.checked_in_at),
        cancelled_at=ensure_utc(reg.cancelled_at),
    )


def _to_participant_response(db: Session, reg: Registration) -> ParticipantResponse:
    base = _to_registration_response(db, reg)
    return ParticipantResponse(
        **base.model_dump(),
        user=ParticipantUserBrief.model_validate(reg.user),
    )


@router.post(
    "/{event_id}/register",
    response_model=RegistrationResponse,
    status_code=status.HTTP_201_CREATED,
)
def register_for_event(
    event_id: int,
    payload: RegisterForEventRequest | None = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> RegistrationResponse:
    reg = register_user_for_event(
        db,
        event_id=event_id,
        user=current_user,
        note=payload.note if payload else None,
    )
    return _to_registration_response(db, reg)


@router.delete("/{event_id}/register", response_model=CancelRegistrationResponse)
def cancel_my_registration(
    event_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CancelRegistrationResponse:
    reg = db.scalar(
        select(Registration).where(
            Registration.event_id == event_id,
            Registration.user_id == current_user.id,
        )
    )
    if reg is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="You are not registered for this event.",
        )
    return cancel_registration(db, reg, cancelled_by_organizer=False)


@router.get("/{event_id}/registrations", response_model=PaginatedParticipantsResponse)
def list_event_participants(
    event_id: int,
    status_filter: RegistrationStatus | None = Query(default=None, alias="status"),
    q: str | None = Query(default=None, max_length=120),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=200),
    organizer: User = Depends(require_verified_organizer),
    db: Session = Depends(get_db),
) -> PaginatedParticipantsResponse:
    event = get_event_or_404(db, event_id)
    assert_can_manage_event(organizer, event)

    filters = [Registration.event_id == event_id]
    if status_filter is not None:
        filters.append(Registration.status == status_filter)
    if q and q.strip():
        pattern = f"%{q.strip()}%"
        filters.append(
            or_(
                User.full_name.ilike(pattern),
                User.email.ilike(pattern),
                User.reg_number.ilike(pattern),
                Registration.ticket_code.ilike(pattern),
            )
        )

    total = int(
        db.scalar(
            select(func.count(Registration.id))
            .select_from(Registration)
            .join(User, User.id == Registration.user_id)
            .where(*filters)
        )
        or 0
    )

    regs = list(
        db.scalars(
            select(Registration)
            .join(User, User.id == Registration.user_id)
            .options(joinedload(Registration.user))
            .where(*filters)
            .order_by(asc(Registration.registered_at), asc(Registration.id))
            .offset((page - 1) * page_size)
            .limit(page_size)
        ).unique().all()
    )

    return PaginatedParticipantsResponse(
        event_id=event.id,
        event_title=event.title,
        capacity=event.capacity,
        counts=get_registration_counts(db, event_id),
        items=[_to_participant_response(db, r) for r in regs],
        meta=build_pagination_meta(page, page_size, total),
    )


@router.get("/{event_id}/registrations/export")
def export_event_participants_csv(
    event_id: int,
    organizer: User = Depends(require_verified_organizer),
    db: Session = Depends(get_db),
) -> StreamingResponse:
    event = get_event_or_404(db, event_id)
    assert_can_manage_event(organizer, event)

    csv_data = build_participants_csv(db, event_id)
    filename = f"campusflow-event-{event_id}-participants.csv"
    return StreamingResponse(
        iter([csv_data]),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.post(
    "/{event_id}/registrations/{registration_id}/check-in",
    response_model=ParticipantResponse,
)
def check_in_participant(
    event_id: int,
    registration_id: int,
    organizer: User = Depends(require_verified_organizer),
    db: Session = Depends(get_db),
) -> ParticipantResponse:
    event = get_event_or_404(db, event_id)
    assert_can_manage_event(organizer, event)

    reg = db.scalars(
        select(Registration)
        .options(joinedload(Registration.user))
        .where(Registration.id == registration_id, Registration.event_id == event_id)
    ).first()
    if reg is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Registration not found for this event.",
        )
    updated = check_in_registration(db, reg)
    return _to_participant_response(db, updated)


@router.post("/{event_id}/check-in-by-code", response_model=ParticipantResponse)
def check_in_participant_by_ticket_code(
    event_id: int,
    payload: CheckInByCodeRequest,
    organizer: User = Depends(require_verified_organizer),
    db: Session = Depends(get_db),
) -> ParticipantResponse:
    event = get_event_or_404(db, event_id)
    assert_can_manage_event(organizer, event)

    code = payload.ticket_code.strip().upper()
    reg = db.scalars(
        select(Registration)
        .options(joinedload(Registration.user))
        .where(Registration.event_id == event_id, Registration.ticket_code == code)
    ).first()
    if reg is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"No registration found with ticket code '{code}' for this event.",
        )
    updated = check_in_registration(db, reg)
    return _to_participant_response(db, updated)


@router.delete(
    "/{event_id}/registrations/{registration_id}",
    response_model=CancelRegistrationResponse,
)
def organizer_remove_participant(
    event_id: int,
    registration_id: int,
    organizer: User = Depends(require_verified_organizer),
    db: Session = Depends(get_db),
) -> CancelRegistrationResponse:
    event = get_event_or_404(db, event_id)
    assert_can_manage_event(organizer, event)

    reg = db.scalar(
        select(Registration).where(
            Registration.id == registration_id,
            Registration.event_id == event_id,
        )
    )
    if reg is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Registration not found for this event.",
        )
    return cancel_registration(db, reg, cancelled_by_organizer=True)
