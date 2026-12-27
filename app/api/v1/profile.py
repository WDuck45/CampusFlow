from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, joinedload

from app.api.deps import get_current_user
from app.core.security import extract_name_from_vit_email
from app.core.time_utils import utcnow
from app.db.session import get_db
from app.models.category import Category
from app.models.engagement import ACTIVE_SEAT_STATUSES, Registration, SavedEvent
from app.models.event import Event, EventStatus
from app.models.user import User, UserInterest
from app.schemas.category import CategoryBrief
from app.schemas.user import ProfileTabResponse, ProfileUpdateRequest
from app.services.events import get_user_past_events

router = APIRouter(prefix="/profile", tags=["Profile Tab"])


def _build_profile_tab(db: Session, user_id: int) -> ProfileTabResponse:
    user = db.scalars(
        select(User)
        .options(joinedload(User.interests).joinedload(UserInterest.category))
        .where(User.id == user_id)
    ).unique().one()

    interests = sorted(
        [
            CategoryBrief(slug=ui.category.slug, name=ui.category.name)
            for ui in user.interests
            if ui.category is not None
        ],
        key=lambda c: c.name.lower(),
    )
    past_events = get_user_past_events(db, user)
    attended_count = sum(1 for item in past_events if item.attended)

    now = utcnow()
    saved_count = int(
        db.scalar(select(func.count(SavedEvent.id)).where(SavedEvent.user_id == user.id)) or 0
    )
    upcoming_reg_count = int(
        db.scalar(
            select(func.count(Registration.id))
            .join(Event, Event.id == Registration.event_id)
            .where(
                Registration.user_id == user.id,
                Registration.status.in_(ACTIVE_SEAT_STATUSES),
                Event.status == EventStatus.PUBLISHED,
                or_(
                    Event.event_end_at >= now,
                    (Event.event_end_at.is_(None) & (Event.event_start_at >= now)),
                ),
            )
        )
        or 0
    )

    return ProfileTabResponse(
        name=user.full_name,
        extracted_name_from_email=extract_name_from_vit_email(user.email),
        email=user.email,
        auth_provider=user.auth_provider,
        avatar_url=user.avatar_url,
        branch=user.branch,
        year_of_study=user.year_of_study,
        reg_number=user.reg_number,
        phone=user.phone,
        role=user.role,
        organization_name=user.organization_name,
        organizer_verification_status=user.organizer_verification_status,
        is_verified_organizer=user.is_verified_organizer,
        interests=interests,
        past_events=past_events,
        past_events_count=len(past_events),
        attended_events_count=attended_count,
        saved_events_count=saved_count,
        upcoming_registrations_count=upcoming_reg_count,
    )


@router.get("", response_model=ProfileTabResponse)
def get_profile_tab(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ProfileTabResponse:
    """Return all Profile tab fields: name, email, branch, year of study, interests, and past events."""
    return _build_profile_tab(db, current_user.id)


@router.patch("", response_model=ProfileTabResponse)
def update_profile_tab(
    payload: ProfileUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ProfileTabResponse:
    """Update configurable Profile tab fields (email remains locked to login identity)."""
    data = payload.model_dump(exclude_unset=True)
    interest_slugs = data.pop("interest_categories", None)

    for field, value in data.items():
        setattr(current_user, field, value)

    if interest_slugs is not None:
        categories: list[Category] = []
        if interest_slugs:
            categories = list(
                db.scalars(select(Category).where(Category.slug.in_(interest_slugs))).all()
            )
            found = {c.slug for c in categories}
            invalid = [s for s in interest_slugs if s not in found]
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
    return _build_profile_tab(db, current_user.id)
