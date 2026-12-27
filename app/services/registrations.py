import csv
import io

from fastapi import HTTPException, status
from sqlalchemy import asc, case, func, or_, select
from sqlalchemy.orm import Session, joinedload

from app.core.security import generate_ticket_code, sanitize_csv_cell
from app.core.time_utils import ensure_utc, utcnow
from app.models.engagement import ACTIVE_SEAT_STATUSES, Registration, RegistrationStatus
from app.models.event import Event, EventStatus
from app.models.user import User
from app.schemas.registration import (
    CancelRegistrationResponse,
    RegistrationSummaryCounts,
)


def _lock_event_row(db: Session, event_id: int) -> Event:
    """Lock the event row on databases supporting SELECT ... FOR UPDATE (e.g., PostgreSQL)."""
    stmt = select(Event).where(Event.id == event_id)
    bind = db.get_bind()
    if bind is not None and bind.dialect.name != "sqlite":
        stmt = stmt.with_for_update()
    event = db.scalar(stmt)
    if event is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Event not found.")
    return event


def _active_seat_count(db: Session, event_id: int) -> int:
    return int(
        db.scalar(
            select(func.count(Registration.id)).where(
                Registration.event_id == event_id,
                Registration.status.in_(ACTIVE_SEAT_STATUSES),
            )
        )
        or 0
    )


def compute_waitlist_position(db: Session, registration: Registration) -> int | None:
    if registration.status != RegistrationStatus.WAITLISTED:
        return None
    pos = db.scalar(
        select(func.count(Registration.id)).where(
            Registration.event_id == registration.event_id,
            Registration.status == RegistrationStatus.WAITLISTED,
            or_(
                Registration.registered_at < registration.registered_at,
                (
                    (Registration.registered_at == registration.registered_at)
                    & (Registration.id <= registration.id)
                ),
            ),
        )
    )
    return int(pos or 1)


def get_registration_counts(db: Session, event_id: int) -> RegistrationSummaryCounts:
    row = db.execute(
        select(
            func.sum(case((Registration.status == RegistrationStatus.REGISTERED, 1), else_=0)).label("registered"),
            func.sum(case((Registration.status == RegistrationStatus.CHECKED_IN, 1), else_=0)).label("checked_in"),
            func.sum(case((Registration.status == RegistrationStatus.WAITLISTED, 1), else_=0)).label("waitlisted"),
            func.sum(case((Registration.status == RegistrationStatus.CANCELLED, 1), else_=0)).label("cancelled"),
        ).where(Registration.event_id == event_id)
    ).one()
    registered = int(row.registered or 0)
    checked_in = int(row.checked_in or 0)
    waitlisted = int(row.waitlisted or 0)
    cancelled = int(row.cancelled or 0)
    return RegistrationSummaryCounts(
        registered=registered,
        checked_in=checked_in,
        waitlisted=waitlisted,
        cancelled=cancelled,
        active_total=registered + checked_in,
    )


def _generate_unique_ticket_code(db: Session) -> str:
    for _ in range(10):
        code = generate_ticket_code()
        exists = db.scalar(select(Registration.id).where(Registration.ticket_code == code))
        if exists is None:
            return code
    raise HTTPException(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        detail="Could not generate a unique ticket code.",
    )


def register_user_for_event(
    db: Session,
    *,
    event_id: int,
    user: User,
    note: str | None = None,
) -> Registration:
    event = _lock_event_row(db, event_id)
    now = utcnow()

    if event.status != EventStatus.PUBLISHED:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Registrations are only open for published events.",
        )

    effective_end = ensure_utc(event.event_end_at) or ensure_utc(event.event_start_at)
    if effective_end is not None and now > effective_end:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="This event has already ended.",
        )

    deadline = ensure_utc(event.registration_deadline)
    if deadline is not None and now > deadline:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="The registration deadline for this event has passed.",
        )

    existing = db.scalar(
        select(Registration).where(
            Registration.event_id == event_id,
            Registration.user_id == user.id,
        )
    )
    if existing is not None and existing.status != RegistrationStatus.CANCELLED:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"You are already {existing.status.value} for this event.",
        )

    active_count = _active_seat_count(db, event_id)
    if event.capacity is not None and active_count >= event.capacity:
        if not event.waitlist_enabled:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="This event has reached full capacity.",
            )
        target_status = RegistrationStatus.WAITLISTED
    else:
        target_status = RegistrationStatus.REGISTERED

    cleaned_note = note.strip() if note and note.strip() else None
    if existing is not None:
        # Reactivate previously cancelled registration cleanly while preserving unique (event_id, user_id)
        existing.status = target_status
        existing.note = cleaned_note
        existing.registered_at = now
        existing.cancelled_at = None
        existing.checked_in_at = None
        existing.promoted_from_waitlist_at = None
        registration = existing
    else:
        registration = Registration(
            event_id=event_id,
            user_id=user.id,
            status=target_status,
            ticket_code=_generate_unique_ticket_code(db),
            note=cleaned_note,
            registered_at=now,
        )
        db.add(registration)

    db.commit()
    db.refresh(registration)
    return registration


def _promote_next_waitlisted(db: Session, event_id: int) -> Registration | None:
    event = _lock_event_row(db, event_id)
    if event.status != EventStatus.PUBLISHED:
        return None
    if event.capacity is not None and _active_seat_count(db, event_id) >= event.capacity:
        return None

    next_reg = db.scalars(
        select(Registration)
        .options(joinedload(Registration.user))
        .where(
            Registration.event_id == event_id,
            Registration.status == RegistrationStatus.WAITLISTED,
        )
        .order_by(asc(Registration.registered_at), asc(Registration.id))
        .limit(1)
    ).first()
    if next_reg is None:
        return None

    next_reg.status = RegistrationStatus.REGISTERED
    next_reg.promoted_from_waitlist_at = utcnow()
    return next_reg


def cancel_registration(
    db: Session,
    registration: Registration,
    *,
    cancelled_by_organizer: bool = False,
) -> CancelRegistrationResponse:
    if registration.status == RegistrationStatus.CANCELLED:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Registration is already cancelled.",
        )
    if registration.status == RegistrationStatus.CHECKED_IN and not cancelled_by_organizer:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Checked-in registrations cannot be cancelled by the attendee.",
        )

    was_holding_seat = registration.status in ACTIVE_SEAT_STATUSES
    registration.status = RegistrationStatus.CANCELLED
    registration.cancelled_at = utcnow()
    db.flush()

    promoted: Registration | None = None
    if was_holding_seat:
        promoted = _promote_next_waitlisted(db, registration.event_id)

    db.commit()
    return CancelRegistrationResponse(
        message="Registration cancelled.",
        cancelled_registration_id=registration.id,
        promoted_registration_id=promoted.id if promoted else None,
        promoted_user_email=promoted.user.email if promoted else None,
    )


def check_in_registration(db: Session, registration: Registration) -> Registration:
    if registration.status == RegistrationStatus.CANCELLED:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Cannot check in a cancelled registration.",
        )
    if registration.status == RegistrationStatus.WAITLISTED:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Waitlisted participants must hold a confirmed seat before check-in.",
        )
    if registration.status == RegistrationStatus.CHECKED_IN:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Participant is already checked in.",
        )

    registration.status = RegistrationStatus.CHECKED_IN
    registration.checked_in_at = utcnow()
    db.commit()
    db.refresh(registration)
    return registration


def build_participants_csv(db: Session, event_id: int) -> str:
    rows = db.scalars(
        select(Registration)
        .options(joinedload(Registration.user))
        .where(Registration.event_id == event_id)
        .order_by(asc(Registration.registered_at), asc(Registration.id))
    ).all()

    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(
        [
            "ticket_code",
            "full_name",
            "reg_number",
            "email",
            "phone",
            "status",
            "registered_at_utc",
            "promoted_from_waitlist_at_utc",
            "checked_in_at_utc",
            "cancelled_at_utc",
            "note",
        ]
    )
    for reg in rows:
        writer.writerow(
            [
                sanitize_csv_cell(reg.ticket_code),
                sanitize_csv_cell(reg.user.full_name),
                sanitize_csv_cell(reg.user.reg_number),
                sanitize_csv_cell(reg.user.email),
                sanitize_csv_cell(reg.user.phone),
                sanitize_csv_cell(reg.status.value),
                sanitize_csv_cell(ensure_utc(reg.registered_at).isoformat() if reg.registered_at else ""),
                sanitize_csv_cell(
                    ensure_utc(reg.promoted_from_waitlist_at).isoformat()
                    if reg.promoted_from_waitlist_at
                    else ""
                ),
                sanitize_csv_cell(ensure_utc(reg.checked_in_at).isoformat() if reg.checked_in_at else ""),
                sanitize_csv_cell(ensure_utc(reg.cancelled_at).isoformat() if reg.cancelled_at else ""),
                sanitize_csv_cell(reg.note),
            ]
        )
    return buffer.getvalue()
