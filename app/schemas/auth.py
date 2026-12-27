from typing import Literal

from pydantic import BaseModel, Field, field_validator

from app.core.security import normalize_and_validate_vit_email
from app.schemas.user import UserProfileResponse


class RegisterRequest(BaseModel):
    email: str = Field(..., examples=["harshil.patel2026@vitstudent.ac.in"])
    password: str = Field(..., min_length=8, max_length=128)
    full_name: str = Field(..., min_length=2, max_length=120)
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
        description="Category slugs selected at signup to power the personalized 'For You' feed.",
        examples=[["technical", "workshop"]],
    )

    @field_validator("email")
    @classmethod
    def validate_vit_email(cls, value: str) -> str:
        return normalize_and_validate_vit_email(value)

    @field_validator("full_name")
    @classmethod
    def strip_name(cls, value: str) -> str:
        cleaned = value.strip()
        if len(cleaned) < 2:
            raise ValueError("Full name must be at least 2 characters.")
        return cleaned

    @field_validator("reg_number")
    @classmethod
    def normalize_reg_number(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip().upper()
        return cleaned or None

    @field_validator("organization_name")
    @classmethod
    def strip_org(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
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
