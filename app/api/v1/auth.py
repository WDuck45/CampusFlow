from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import RedirectResponse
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
from app.schemas.auth import (
    AuthTokenResponse,
    GoogleAuthTokenResponse,
    GoogleConfigResponse,
    GoogleLoginRequest,
    GoogleOAuthStartResponse,
    LoginRequest,
    RegisterRequest,
)
from app.schemas.category import CategoryBrief
from app.schemas.user import UserProfileResponse
from app.services.google_auth import (
    build_google_authorization_url,
    create_oauth_state_token,
    exchange_google_auth_code,
    verify_google_id_token,
    verify_oauth_state_token,
)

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


def _load_hydrated_user(db: Session, user_id: int) -> User:
    return db.scalars(
        select(User)
        .options(joinedload(User.interests).joinedload(UserInterest.category))
        .where(User.id == user_id)
    ).unique().one()


def _resolve_categories(db: Session, slugs: list[str]) -> list[Category]:
    if not slugs:
        return []
    categories = list(db.scalars(select(Category).where(Category.slug.in_(slugs))).all())
    found_slugs = {c.slug for c in categories}
    invalid_slugs = [s for s in slugs if s not in found_slugs]
    if invalid_slugs:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unknown interest categories: {', '.join(invalid_slugs)}.",
        )
    return categories


def _resolve_organizer_status(
    db: Session,
    *,
    email: str,
    role_requested: str,
    organization_name: str | None,
) -> tuple[UserRole, OrganizerVerificationStatus, object, str | None, str | None]:
    settings = get_settings()
    if role_requested != "organizer":
        return (
            UserRole.STUDENT,
            OrganizerVerificationStatus.NOT_REQUESTED,
            None,
            None,
            organization_name,
        )

    allowlisted = db.scalar(select(ApprovedOrganizer).where(ApprovedOrganizer.email == email))
    in_env_allowlist = email in settings.allowlisted_organizer_emails
    if allowlisted is not None or in_env_allowlist:
        resolved_org = organization_name or (allowlisted.organization_name if allowlisted else None)
        return (
            UserRole.ORGANIZER,
            OrganizerVerificationStatus.APPROVED,
            utcnow(),
            "external_allowlist",
            resolved_org,
        )

    if not organization_name:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="organization_name is required when registering as an organizer.",
        )
    return (
        UserRole.ORGANIZER,
        OrganizerVerificationStatus.PENDING,
        None,
        None,
        organization_name,
    )


def _upsert_google_user(
    db: Session,
    *,
    google_sub: str,
    email: str,
    google_name: str | None,
    avatar_url: str | None,
    onboarding: GoogleLoginRequest | None = None,
) -> tuple[User, bool]:
    """Authenticate an existing Google/local VIT user or create a new Google-authenticated user."""
    user = db.scalars(
        select(User)
        .options(joinedload(User.interests).joinedload(UserInterest.category))
        .where(User.google_sub == google_sub)
    ).unique().first()
    if user is not None:
        if not user.is_active:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="This account has been deactivated.",
            )
        if avatar_url and user.avatar_url != avatar_url:
            user.avatar_url = avatar_url
            db.commit()
            user = _load_hydrated_user(db, user.id)
        return user, False

    existing_by_email = db.scalars(
        select(User)
        .options(joinedload(User.interests).joinedload(UserInterest.category))
        .where(User.email == email)
    ).unique().first()
    if existing_by_email is not None:
        if existing_by_email.google_sub and existing_by_email.google_sub != google_sub:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="This email is already linked to a different Google account.",
            )
        if not existing_by_email.is_active:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="This account has been deactivated.",
            )
        existing_by_email.google_sub = google_sub
        existing_by_email.auth_provider = (
            "both" if existing_by_email.password_hash else "google"
        )
        if avatar_url:
            existing_by_email.avatar_url = avatar_url
        db.commit()
        return _load_hydrated_user(db, existing_by_email.id), False

    # Create a brand-new user account restricted to @vitstudent.ac.in
    categories = _resolve_categories(db, onboarding.interest_categories if onboarding else [])
    role, verification_status, verified_at, verified_by, org_name = _resolve_organizer_status(
        db,
        email=email,
        role_requested=onboarding.role if onboarding else "student",
        organization_name=onboarding.organization_name if onboarding else None,
    )
    resolved_name = extract_name_from_vit_email(email) if not google_name else google_name

    user = User(
        email=email,
        password_hash=None,
        auth_provider="google",
        google_sub=google_sub,
        avatar_url=avatar_url,
        full_name=resolved_name,
        branch=onboarding.branch if onboarding else None,
        year_of_study=onboarding.year_of_study if onboarding else None,
        reg_number=onboarding.reg_number if onboarding else None,
        phone=onboarding.phone if onboarding else None,
        role=role,
        organization_name=org_name,
        organizer_verification_status=verification_status,
        organizer_proof_note=(
            onboarding.organizer_proof_note
            if onboarding and onboarding.role == "organizer"
            else None
        ),
        organizer_verified_at=verified_at,  # type: ignore[arg-type]
        organizer_verified_by=verified_by,
    )
    db.add(user)
    db.flush()
    for category in categories:
        db.add(UserInterest(user_id=user.id, category_id=category.id))
    db.commit()
    return _load_hydrated_user(db, user.id), True


@router.post("/register", response_model=AuthTokenResponse, status_code=status.HTTP_201_CREATED)
def register(payload: RegisterRequest, db: Session = Depends(get_db)) -> AuthTokenResponse:
    existing = db.scalar(select(User).where(User.email == payload.email))
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email address already exists.",
        )

    categories = _resolve_categories(db, payload.interest_categories)
    role, verification_status, verified_at, verified_by, org_name = _resolve_organizer_status(
        db,
        email=payload.email,
        role_requested=payload.role,
        organization_name=payload.organization_name,
    )
    resolved_name = payload.full_name or extract_name_from_vit_email(payload.email)

    user = User(
        email=payload.email,
        password_hash=hash_password(payload.password),
        auth_provider="local",
        full_name=resolved_name,
        branch=payload.branch,
        year_of_study=payload.year_of_study,
        reg_number=payload.reg_number,
        phone=payload.phone,
        role=role,
        organization_name=org_name,
        organizer_verification_status=verification_status,
        organizer_proof_note=payload.organizer_proof_note if payload.role == "organizer" else None,
        organizer_verified_at=verified_at,  # type: ignore[arg-type]
        organizer_verified_by=verified_by,
    )
    db.add(user)
    db.flush()

    for category in categories:
        db.add(UserInterest(user_id=user.id, category_id=category.id))

    db.commit()
    return _issue_auth_response(_load_hydrated_user(db, user.id))


@router.post("/login", response_model=AuthTokenResponse)
def login(payload: LoginRequest, db: Session = Depends(get_db)) -> AuthTokenResponse:
    user = db.scalars(
        select(User)
        .options(joinedload(User.interests).joinedload(UserInterest.category))
        .where(User.email == payload.email)
    ).unique().first()
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    if not user.password_hash:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="This account uses Google Sign-In. Please sign in with your @vitstudent.ac.in Google account.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    if not verify_password(payload.password, user.password_hash):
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


@router.get("/google/config", response_model=GoogleConfigResponse)
def get_google_auth_config() -> GoogleConfigResponse:
    """Expose public Google Sign-In configuration including the restricted VIT hosted domain."""
    settings = get_settings()
    client_ids = settings.google_client_ids_list
    return GoogleConfigResponse(
        enabled=bool(client_ids),
        client_id=client_ids[0] if client_ids else None,
        allowed_domain=settings.ALLOWED_EMAIL_DOMAIN,
        hosted_domain_param=settings.ALLOWED_EMAIL_DOMAIN,
    )


@router.post("/google", response_model=GoogleAuthTokenResponse)
def login_with_google(
    payload: GoogleLoginRequest,
    db: Session = Depends(get_db),
) -> GoogleAuthTokenResponse:
    """Verify a Google ID token restricted strictly to @vitstudent.ac.in and sign in or register."""
    identity = verify_google_id_token(payload.id_token)
    user, is_new_user = _upsert_google_user(
        db,
        google_sub=identity.sub,
        email=identity.email,
        google_name=identity.name,
        avatar_url=identity.picture,
        onboarding=payload,
    )
    base = _issue_auth_response(user)
    return GoogleAuthTokenResponse(**base.model_dump(), is_new_user=is_new_user)


@router.get("/google/login", response_model=GoogleOAuthStartResponse)
def start_google_oauth_flow(
    redirect: bool = Query(
        default=False,
        description="Set true to HTTP-redirect directly to Google's @vitstudent.ac.in sign-in screen.",
    ),
):
    """Generate a CSRF-protected Google OAuth 2.0 URL restricted with hd=vitstudent.ac.in."""
    settings = get_settings()
    state = create_oauth_state_token()
    auth_url = build_google_authorization_url(state)
    if redirect:
        return RedirectResponse(url=auth_url, status_code=status.HTTP_302_FOUND)
    return GoogleOAuthStartResponse(
        authorization_url=auth_url,
        state=state,
        allowed_domain=settings.ALLOWED_EMAIL_DOMAIN,
    )


@router.get("/google/callback", response_model=GoogleAuthTokenResponse)
def google_oauth_callback(
    code: str = Query(..., min_length=1),
    state: str = Query(..., min_length=1),
    db: Session = Depends(get_db),
) -> GoogleAuthTokenResponse:
    """Handle Google OAuth 2.0 callback, verify state + ID token + @vitstudent.ac.in, and issue JWT."""
    verify_oauth_state_token(state)
    raw_id_token = exchange_google_auth_code(code)
    identity = verify_google_id_token(raw_id_token)
    user, is_new_user = _upsert_google_user(
        db,
        google_sub=identity.sub,
        email=identity.email,
        google_name=identity.name,
        avatar_url=identity.picture,
    )
    base = _issue_auth_response(user)
    return GoogleAuthTokenResponse(**base.model_dump(), is_new_user=is_new_user)
