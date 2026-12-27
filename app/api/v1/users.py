from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import desc, select
from sqlalchemy.orm import Session, joinedload

from app.api.deps import get_current_user
from app.api.v1.auth import serialize_user_profile
from app.core.time_utils import ensure_utc, utcnow
from app.db.session import get_db
from app.models.category import Category
from app.models.engagement import Registration, RegistrationStatus, SavedEvent
from app.models.event import Event
from app.models.user import (
    ApprovedOrganizer,
    OrganizerVerificationStatus,
    User,
    UserInterest,
    UserRole,
)
from app.schemas.event import EventCardResponse
from app.schemas.registration import MyRegistrationResponse
from app.schemas.user import (
    OrganizerVerificationRequestBody,
    PastEventRecordResponse,
    UpdateInterestsRequest,
    UserProfileResponse,
    UserUpdateRequest,
)
from app.services.events import get_user_past_events, serialize_event_cards
from app.services.registrations import compute_waitlist_position

router = APIRouter(prefix="/users", tags=["Users"])


def _reload_user(db: Session, user_id: int) -> User:
    return db.scalars(
        select(User)
        .options(joinedload(User.interests).joinedload(UserInterest.category))
        .where(User.id == user_id)
    ).unique().one()


@router.get("/me", response_model=UserProfileResponse)
def get_me(current_user: User = Depends(get_current_user)) -> UserProfileResponse:
    return serialize_user_profile(current_user)


@router.patch("/me", response_model=UserProfileResponse)
def update_me(
    payload: UserUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> UserProfileResponse:
    data = payload.model_dump(exclude_unset=True)
    for field, value in data.items():
        setattr(current_user, field, value)
    db.commit()
    return serialize_user_profile(_reload_user(db, current_user.id))


@router.put("/me/interests", response_model=UserProfileResponse)
def update_my_interests(
    payload: UpdateInterestsRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> UserProfileResponse:
    categories: list[Category] = []
    if payload.interest_categories:
        categories = list(
            db.scalars(
                select(Category).where(Category.slug.in_(payload.interest_categories))
            ).all()
        )
        found = {c.slug for c in categories}
        invalid = [s for s in payload.interest_categories if s not in found]
        if invalid:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Unknown interest categories: {', '.join(invalid)}.",
            )

    existing_interests = list(
        db.scalars(select(UserInterest).where(UserInterest.user_id == current_user.id)).all()
    )
    for item in existing_interests:
        db.delete(item)
    db.flush()

    for category in categories:
        db.add(UserInterest(user_id=current_user.id, category_id=category.id))

    db.commit()
    return serialize_user_profile(_reload_user(db, current_user.id))


@router.post("/me/request-organizer", response_model=UserProfileResponse)
def request_organizer_verification(
    payload: OrganizerVerificationRequestBody,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> UserProfileResponse:
    if current_user.is_verified_organizer:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Your account is already verified to organize events.",
        )

    current_user.role = UserRole.ORGANIZER
    current_user.organization_name = payload.organization_name.strip()
    current_user.organizer_proof_note = payload.proof_note.strip() if payload.proof_note else None
    current_user.organizer_rejection_reason = None

    allowlisted = db.scalar(
        select(ApprovedOrganizer).where(ApprovedOrganizer.email == current_user.email)
    )
    if allowlisted is not None:
        current_user.organizer_verification_status = OrganizerVerificationStatus.APPROVED
        current_user.organizer_verified_at = utcnow()
        current_user.organizer_verified_by = "external_allowlist"
    else:
        current_user.organizer_verification_status = OrganizerVerificationStatus.PENDING

    db.commit()
    return serialize_user_profile(_reload_user(db, current_user.id))


@router.get("/me/saved-events", response_model=list[EventCardResponse])
def get_my_saved_events(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[EventCardResponse]:
    saved_rows = db.scalars(
        select(SavedEvent)
        .options(joinedload(SavedEvent.event).joinedload(Event.category))
        .where(SavedEvent.user_id == current_user.id)
        .order_by(desc(SavedEvent.created_at))
    ).unique().all()
    events = [row.event for row in saved_rows if row.event is not None]
    return serialize_event_cards(db, events, current_user)


@router.get("/me/registrations", response_model=list[MyRegistrationResponse])
def get_my_registrations(
    status_filter: RegistrationStatus | None = Query(default=None, alias="status"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[MyRegistrationResponse]:
    stmt = (
        select(Registration)
        .options(joinedload(Registration.event).joinedload(Event.category))
        .where(Registration.user_id == current_user.id)
        .order_by(desc(Registration.registered_at))
    )
    if status_filter is not None:
        stmt = stmt.where(Registration.status == status_filter)

    regs = list(db.scalars(stmt).unique().all())
    event_cards = serialize_event_cards(db, [r.event for r in regs], current_user)
    card_by_event_id = {card.id: card for card in event_cards}

    results: list[MyRegistrationResponse] = []
    for reg in regs:
        results.append(
            MyRegistrationResponse(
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
                event=card_by_event_id[reg.event_id],
            )
        )
    return results


@router.get("/me/past-events", response_model=list[PastEventRecordResponse])
def get_my_past_events(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[PastEventRecordResponse]:
    """Return past or completed events the user participated in."""
    return get_user_past_events(db, current_user)
