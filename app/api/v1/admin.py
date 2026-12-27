from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import asc, select
from sqlalchemy.orm import Session, joinedload

from app.api.deps import require_admin_or_api_key
from app.api.v1.auth import serialize_user_profile
from app.core.security import normalize_and_validate_vit_email
from app.core.time_utils import utcnow
from app.db.session import get_db
from app.models.user import (
    ApprovedOrganizer,
    OrganizerVerificationStatus,
    User,
    UserInterest,
    UserRole,
)
from app.schemas.user import (
    ApprovedOrganizerCreateRequest,
    ApprovedOrganizerResponse,
    OrganizerVerifyDecisionRequest,
    UserProfileResponse,
)

router = APIRouter(prefix="/admin", tags=["Admin & External Verification"])


@router.get("/organizers/pending", response_model=list[UserProfileResponse])
def list_pending_organizers(
    _actor: str = Depends(require_admin_or_api_key),
    db: Session = Depends(get_db),
) -> list[UserProfileResponse]:
    users = db.scalars(
        select(User)
        .options(joinedload(User.interests).joinedload(UserInterest.category))
        .where(
            User.organizer_verification_status == OrganizerVerificationStatus.PENDING
        )
        .order_by(asc(User.created_at))
    ).unique().all()
    return [serialize_user_profile(u) for u in users]


@router.post("/organizers/{user_id}/verify", response_model=UserProfileResponse)
def verify_organizer(
    user_id: int,
    payload: OrganizerVerifyDecisionRequest,
    actor: str = Depends(require_admin_or_api_key),
    db: Session = Depends(get_db),
) -> UserProfileResponse:
    user = db.scalars(
        select(User)
        .options(joinedload(User.interests).joinedload(UserInterest.category))
        .where(User.id == user_id)
    ).unique().first()
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")

    if payload.decision == "approved":
        user.role = UserRole.ORGANIZER if user.role != UserRole.ADMIN else UserRole.ADMIN
        user.organizer_verification_status = OrganizerVerificationStatus.APPROVED
        user.organizer_verified_at = utcnow()
        user.organizer_verified_by = actor
        user.organizer_rejection_reason = None
        if payload.organization_name:
            user.organization_name = payload.organization_name.strip()
    else:
        user.organizer_verification_status = OrganizerVerificationStatus.REJECTED
        user.organizer_verified_at = None
        user.organizer_verified_by = actor
        user.organizer_rejection_reason = payload.reason.strip() if payload.reason else None

    db.commit()
    db.refresh(user)
    return serialize_user_profile(user)


@router.get("/allowlist", response_model=list[ApprovedOrganizerResponse])
def list_allowlisted_organizers(
    _actor: str = Depends(require_admin_or_api_key),
    db: Session = Depends(get_db),
) -> list[ApprovedOrganizerResponse]:
    rows = db.scalars(select(ApprovedOrganizer).order_by(asc(ApprovedOrganizer.email))).all()
    return [ApprovedOrganizerResponse.model_validate(r) for r in rows]


@router.post(
    "/allowlist",
    response_model=ApprovedOrganizerResponse,
    status_code=status.HTTP_201_CREATED,
)
def add_allowlisted_organizer(
    payload: ApprovedOrganizerCreateRequest,
    actor: str = Depends(require_admin_or_api_key),
    db: Session = Depends(get_db),
) -> ApprovedOrganizerResponse:
    existing = db.scalar(
        select(ApprovedOrganizer).where(ApprovedOrganizer.email == payload.email)
    )
    if existing is not None:
        existing.organization_name = payload.organization_name.strip()
        existing.notes = payload.notes.strip() if payload.notes else None
        existing.added_by = actor
        record = existing
    else:
        record = ApprovedOrganizer(
            email=payload.email,
            organization_name=payload.organization_name.strip(),
            notes=payload.notes.strip() if payload.notes else None,
            added_by=actor,
        )
        db.add(record)

    # Also auto-approve if that user already has a pending request
    matching_user = db.scalar(select(User).where(User.email == payload.email))
    if (
        matching_user is not None
        and matching_user.organizer_verification_status == OrganizerVerificationStatus.PENDING
    ):
        matching_user.role = UserRole.ORGANIZER
        matching_user.organizer_verification_status = OrganizerVerificationStatus.APPROVED
        matching_user.organizer_verified_at = utcnow()
        matching_user.organizer_verified_by = f"allowlist:{actor}"
        if not matching_user.organization_name:
            matching_user.organization_name = payload.organization_name.strip()

    db.commit()
    db.refresh(record)
    return ApprovedOrganizerResponse.model_validate(record)


@router.delete("/allowlist/{email}", status_code=status.HTTP_204_NO_CONTENT)
def remove_allowlisted_organizer(
    email: str,
    _actor: str = Depends(require_admin_or_api_key),
    db: Session = Depends(get_db),
) -> Response:
    try:
        normalized = normalize_and_validate_vit_email(email)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))

    record = db.scalar(select(ApprovedOrganizer).where(ApprovedOrganizer.email == normalized))
    if record is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Email not found in organizer allowlist.",
        )
    db.delete(record)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
