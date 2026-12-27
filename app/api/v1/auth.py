from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.core.config import get_settings
from app.core.security import (
    create_access_token,
    extract_name_from_vit_email,
    hash_password,
    verify_password,
)
from app.core.time_utils import utcnow
from app.db.session import get_db
from app.models.category import Category
from app.models.user import (
    ApprovedOrganizer,
    OrganizerVerificationStatus,
    User,
    UserInterest,
    UserRole,
)
from app.schemas.auth import AuthTokenResponse, LoginRequest, RegisterRequest
from app.schemas.category import CategoryBrief
from app.schemas.user import UserProfileResponse

router = APIRouter(prefix="/auth", tags=["Authentication"])


def serialize_user_profile(user: User) -> UserProfileResponse:
    interests = sorted(
        [
            CategoryBrief(slug=ui.category.slug, name=ui.category.name)
            for ui in user.interests
            if ui.category is not None
        ],
        key=lambda c: c.name.lower(),
    )
    return UserProfileResponse(
        id=user.id,
        email=user.email,
        full_name=user.full_name,
        extracted_name_from_email=extract_name_from_vit_email(user.email),
        branch=user.branch,
        year_of_study=user.year_of_study,
        reg_number=user.reg_number,
        phone=user.phone,
        role=user.role,
        organization_name=user.organization_name,
        organizer_verification_status=user.organizer_verification_status,
        is_verified_organizer=user.is_verified_organizer,
        organizer_proof_note=user.organizer_proof_note,
        organizer_verified_at=user.organizer_verified_at,
        organizer_verified_by=user.organizer_verified_by,
        organizer_rejection_reason=user.organizer_rejection_reason,
        interests=interests,
        created_at=user.created_at,
    )


def _issue_auth_response(user: User) -> AuthTokenResponse:
    settings = get_settings()
    token = create_access_token(
        subject=user.id,
        extra_claims={
            "email": user.email,
            "role": user.role.value,
            "is_verified_organizer": user.is_verified_organizer,
        },
    )
    return AuthTokenResponse(
        access_token=token,
        expires_in_seconds=settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
        user=serialize_user_profile(user),
    )


@router.post("/register", response_model=AuthTokenResponse, status_code=status.HTTP_201_CREATED)
def register(payload: RegisterRequest, db: Session = Depends(get_db)) -> AuthTokenResponse:
    existing = db.scalar(select(User).where(User.email == payload.email))
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email address already exists.",
        )

    categories: list[Category] = []
    if payload.interest_categories:
        categories = list(
            db.scalars(
                select(Category).where(Category.slug.in_(payload.interest_categories))
            ).all()
        )
        found_slugs = {c.slug for c in categories}
        invalid_slugs = [s for s in payload.interest_categories if s not in found_slugs]
        if invalid_slugs:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Unknown interest categories: {', '.join(invalid_slugs)}.",
            )

    settings = get_settings()
    role = UserRole.STUDENT
    verification_status = OrganizerVerificationStatus.NOT_REQUESTED
    verified_at = None
    verified_by = None
    org_name = payload.organization_name

    if payload.role == "organizer":
        allowlisted = db.scalar(
            select(ApprovedOrganizer).where(ApprovedOrganizer.email == payload.email)
        )
        in_env_allowlist = payload.email in settings.allowlisted_organizer_emails

        if allowlisted is not None or in_env_allowlist:
            role = UserRole.ORGANIZER
            verification_status = OrganizerVerificationStatus.APPROVED
            verified_at = utcnow()
            verified_by = "external_allowlist"
            if not org_name and allowlisted is not None:
                org_name = allowlisted.organization_name
        else:
            if not org_name:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="organization_name is required when registering as an organizer.",
                )
            role = UserRole.ORGANIZER
            verification_status = OrganizerVerificationStatus.PENDING

    resolved_name = payload.full_name or extract_name_from_vit_email(payload.email)

    user = User(
        email=payload.email,
        password_hash=hash_password(payload.password),
        full_name=resolved_name,
        branch=payload.branch,
        year_of_study=payload.year_of_study,
        reg_number=payload.reg_number,
        phone=payload.phone,
        role=role,
        organization_name=org_name,
        organizer_verification_status=verification_status,
        organizer_proof_note=payload.organizer_proof_note if payload.role == "organizer" else None,
        organizer_verified_at=verified_at,
        organizer_verified_by=verified_by,
    )
    db.add(user)
    db.flush()

    for category in categories:
        db.add(UserInterest(user_id=user.id, category_id=category.id))

    db.commit()
    hydrated = db.scalars(
        select(User)
        .options(joinedload(User.interests).joinedload(UserInterest.category))
        .where(User.id == user.id)
    ).unique().one()
    return _issue_auth_response(hydrated)


@router.post("/login", response_model=AuthTokenResponse)
def login(payload: LoginRequest, db: Session = Depends(get_db)) -> AuthTokenResponse:
    user = db.scalars(
        select(User)
        .options(joinedload(User.interests).joinedload(UserInterest.category))
        .where(User.email == payload.email)
    ).unique().first()
    if user is None or not verify_password(payload.password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="This account has been deactivated.",
        )
    return _issue_auth_response(user)
