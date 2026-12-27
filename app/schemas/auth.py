from typing import Literal

from pydantic import BaseModel, Field, field_validator

from app.core.security import normalize_and_validate_vit_email
from app.schemas.user import UserProfileResponse


class RegisterRequest(BaseModel):
    email: str = Field(..., examples=["harshil.patel2026@vitstudent.ac.in"])
    password: str = Field(..., min_length=8, max_length=128)
    full_name: str | None = Field(
        default=None,
        max_length=120,
        description="Optional. If omitted, automatically extracted from the @vitstudent.ac.in email.",
    )
    branch: str | None = Field(default=None, max_length=100, examples=["CSE"])
    year_of_study: int | None = Field(default=None, ge=1, le=5, examples=[1])
    reg_number: str | None = Field(default=None, max_length=32, examples=["26BCE0123"])
    phone: str | None = Field(default=None, max_length=32)
    role: Literal["student", "organizer"] = Field(
        default="student",
        description="Choose 'organizer' to request external verification for hosting events.",
    )
    organization_name: str | None = Field(
        default=None,
        max_length=150,
        description="Student chapter, club, or community name (required when requesting organizer access).",
    )
    organizer_proof_note: str | None = Field(
        default=None,
        max_length=500,
        description="Optional note/reference to help admins externally confirm organizer status.",
    )
    interest_categories: list[str] = Field(
        default_factory=list,
        description="Sub-tab slugs selected at first signup to power the personalized 'For You' feed.",
        examples=[["workshop", "technical"]],
    )

    @field_validator("email")
    @classmethod
    def validate_vit_email(cls, value: str) -> str:
        return normalize_and_validate_vit_email(value)

    @field_validator("full_name", "branch", "organization_name")
    @classmethod
    def strip_optional(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None

    @field_validator("reg_number")
    @classmethod
    def normalize_reg_number(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip().upper()
        return cleaned or None

    @field_validator("interest_categories")
    @classmethod
    def normalize_interests(cls, values: list[str]) -> list[str]:
        seen: set[str] = set()
        result: list[str] = []
        for raw in values:
            slug = raw.strip().lower()
            if slug and slug not in seen:
                seen.add(slug)
                result.append(slug)
        return result


class LoginRequest(BaseModel):
    email: str = Field(..., examples=["harshil.patel2026@vitstudent.ac.in"])
    password: str = Field(..., min_length=1, max_length=128)

    @field_validator("email")
    @classmethod
    def validate_vit_email(cls, value: str) -> str:
        return normalize_and_validate_vit_email(value)


class AuthTokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in_seconds: int
    user: UserProfileResponse


class GoogleAuthTokenResponse(AuthTokenResponse):
    is_new_user: bool = False


class GoogleConfigResponse(BaseModel):
    enabled: bool
    client_id: str | None = None
    allowed_domain: str
    hosted_domain_param: str


class GoogleOAuthStartResponse(BaseModel):
    authorization_url: str
    state: str
    allowed_domain: str


class GoogleLoginRequest(BaseModel):
    id_token: str = Field(..., min_length=10, description="Google OIDC ID token returned by Google Sign-In.")
    branch: str | None = Field(default=None, max_length=100, examples=["CSE"])
    year_of_study: int | None = Field(default=None, ge=1, le=5, examples=[1])
    reg_number: str | None = Field(default=None, max_length=32, examples=["26BCE0123"])
    phone: str | None = Field(default=None, max_length=32)
    role: Literal["student", "organizer"] = Field(
        default="student",
        description="Only applied when creating a new account; organizer hosting still requires external verification.",
    )
    organization_name: str | None = Field(default=None, max_length=150)
    organizer_proof_note: str | None = Field(default=None, max_length=500)
    interest_categories: list[str] = Field(
        default_factory=list,
        description="Sub-tab slugs selected during first Google sign-in.",
    )

    @field_validator("branch", "organization_name")
    @classmethod
    def strip_optional(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None

    @field_validator("reg_number")
    @classmethod
    def normalize_reg_number(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip().upper()
        return cleaned or None

    @field_validator("interest_categories")
    @classmethod
    def normalize_interests(cls, values: list[str]) -> list[str]:
        seen: set[str] = set()
        result: list[str] = []
        for raw in values:
            slug = raw.strip().lower()
            if slug and slug not in seen:
                seen.add(slug)
                result.append(slug)
        return result
