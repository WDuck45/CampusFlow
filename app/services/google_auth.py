"""Google OAuth 2.0 / OIDC verification strictly restricted to @vitstudent.ac.in."""

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from urllib.parse import urlencode
from uuid import uuid4

from fastapi import HTTPException, status
from google.auth.transport import requests as google_requests
from google.oauth2 import id_token as google_id_token
import httpx
import jwt

from app.core.config import get_settings
from app.core.security import normalize_and_validate_vit_email

GOOGLE_AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"
ALLOWED_ISSUERS = ("accounts.google.com", "https://accounts.google.com")
OAUTH_STATE_PURPOSE = "google_oauth_state"


@dataclass(frozen=True)
class GoogleIdentity:
    sub: str
    email: str
    email_verified: bool
    hosted_domain: str
    name: str | None = None
    picture: str | None = None


def create_oauth_state_token(expires_minutes: int = 10) -> str:
    """Create a short-lived signed JWT used as the OAuth 2.0 CSRF state parameter."""
    settings = get_settings()
    now = datetime.now(timezone.utc)
    payload = {
        "purpose": OAUTH_STATE_PURPOSE,
        "nonce": uuid4().hex,
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(minutes=expires_minutes)).timestamp()),
    }
    return jwt.encode(payload, settings.SECRET_KEY, algorithm=settings.JWT_ALGORITHM)


def verify_oauth_state_token(state: str) -> None:
    """Verify the signed OAuth 2.0 CSRF state token."""
    settings = get_settings()
    try:
        payload = jwt.decode(
            state,
            settings.SECRET_KEY,
            algorithms=[settings.JWT_ALGORITHM],
        )
    except jwt.PyJWTError:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid or expired Google OAuth state parameter.",
        )
    if payload.get("purpose") != OAUTH_STATE_PURPOSE:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid Google OAuth state token purpose.",
        )


def _require_google_client_ids() -> list[str]:
    client_ids = get_settings().google_client_ids_list
    if not client_ids:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Google Sign-In is not configured on the server (set GOOGLE_CLIENT_ID).",
        )
    return client_ids


def build_google_authorization_url(state: str) -> str:
    """Build the Google OAuth 2.0 consent URL scoped to the VIT hosted domain."""
    settings = get_settings()
    client_ids = _require_google_client_ids()
    params = {
        "client_id": client_ids[0],
        "redirect_uri": settings.GOOGLE_REDIRECT_URI,
        "response_type": "code",
        "scope": "openid email profile",
        "hd": settings.ALLOWED_EMAIL_DOMAIN,
        "prompt": "select_account",
        "state": state,
    }
    return f"{GOOGLE_AUTH_URL}?{urlencode(params)}"


def verify_google_id_token(raw_id_token: str) -> GoogleIdentity:
    """Verify a Google ID token and strictly enforce @vitstudent.ac.in + hd claim."""
    settings = get_settings()
    client_ids = _require_google_client_ids()
    allowed_domain = settings.ALLOWED_EMAIL_DOMAIN

    claims: dict | None = None
    last_error: Exception | None = None
    request_adapter = google_requests.Request()
    for aud in client_ids:
        try:
            claims = google_id_token.verify_oauth2_token(
                raw_id_token,
                request_adapter,
                audience=aud,
            )
            break
        except ValueError as exc:
            last_error = exc

    if claims is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=f"Invalid or expired Google ID token: {last_error or 'verification failed'}",
        )

    issuer = claims.get("iss")
    if issuer not in ALLOWED_ISSUERS:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid Google ID token issuer.",
        )

    sub = str(claims.get("sub") or "").strip()
    if not sub:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Google ID token is missing the subject ('sub') claim.",
        )

    if claims.get("email_verified") is not True:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Your Google email address must be verified before signing in.",
        )

    raw_email = str(claims.get("email") or "")
    try:
        email = normalize_and_validate_vit_email(raw_email, allowed_domain=allowed_domain)
    except ValueError:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Only @{allowed_domain} Google accounts are allowed to sign in to CampusFlow.",
        )

    hosted_domain = str(claims.get("hd") or "").strip().lower()
    if hosted_domain != allowed_domain:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=(
                f"Google account must belong to the @{allowed_domain} Google Workspace "
                "organization (missing or mismatched 'hd' claim)."
            ),
        )

    name = str(claims.get("name")).strip() if claims.get("name") else None
    picture = str(claims.get("picture")).strip() if claims.get("picture") else None
    return GoogleIdentity(
        sub=sub,
        email=email,
        email_verified=True,
        hosted_domain=hosted_domain,
        name=name or None,
        picture=picture or None,
    )


def exchange_google_auth_code(code: str) -> str:
    """Exchange an OAuth 2.0 authorization code for a Google ID token."""
    settings = get_settings()
    client_ids = _require_google_client_ids()
    if not settings.GOOGLE_CLIENT_SECRET.strip():
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Google OAuth callback is not configured (set GOOGLE_CLIENT_SECRET).",
        )

    try:
        resp = httpx.post(
            GOOGLE_TOKEN_URL,
            data={
                "code": code,
                "client_id": client_ids[0],
                "client_secret": settings.GOOGLE_CLIENT_SECRET,
                "redirect_uri": settings.GOOGLE_REDIRECT_URI,
                "grant_type": "authorization_code",
            },
            timeout=10.0,
        )
    except httpx.HTTPError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Failed to contact Google token endpoint: {exc}",
        )

    if resp.status_code != 200:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Google rejected the authorization code.",
        )

    token_payload = resp.json()
    raw_id_token = token_payload.get("id_token")
    if not raw_id_token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Google token response did not include an id_token.",
        )
    return str(raw_id_token)
