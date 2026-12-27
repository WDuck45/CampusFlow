from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.core.security import normalize_and_validate_vit_email
from app.models.user import OrganizerVerificationStatus, UserRole
from app.schemas.category import CategoryBrief


class UserProfileResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    email: str
    full_name: str
    reg_number: str | None = None
    phone: str | None = None
    role: UserRole
    organization_name: str | None = None
    organizer_verification_status: OrganizerVerificationStatus
    is_verified_organizer: bool
    organizer_proof_note: str | None = None
    organizer_verified_at: datetime | None = None
    organizer_verified_by: str | None = None
    organizer_rejection_reason: str | None = None
    interests: list[CategoryBrief] = Field(default_factory=list)
    created_at: datetime


class UserUpdateRequest(BaseModel):
    full_name: str | None = Field(default=None, min_length=2, max_length=120)
    reg_number: str | None = Field(default=None, max_length=32)
    phone: str | None = Field(default=None, max_length=32)
    organization_name: str | None = Field(default=None, max_length=150)

    @field_validator("full_name", "reg_number", "phone", "organization_name")
    @classmethod
    def strip_optional(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None


class UpdateInterestsRequest(BaseModel):
    interest_categories: list[str] = Field(
        ...,
        description="List of category slugs to use for 'For You' recommendations.",
        examples=[["technical", "workshop"]],
    )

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


class OrganizerVerificationRequestBody(BaseModel):
    organization_name: str = Field(..., min_length=2, max_length=150)
    proof_note: str | None = Field(default=None, max_length=500)


class OrganizerVerifyDecisionRequest(BaseModel):
    decision: Literal["approved", "rejected"]
    organization_name: str | None = Field(default=None, max_length=150)
    reason: str | None = Field(default=None, max_length=500)


class ApprovedOrganizerCreateRequest(BaseModel):
    email: str
    organization_name: str = Field(..., min_length=2, max_length=150)
    notes: str | None = Field(default=None, max_length=500)

    @field_validator("email")
    @classmethod
    def validate_vit_email(cls, value: str) -> str:
        return normalize_and_validate_vit_email(value)


class ApprovedOrganizerResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    email: str
    organization_name: str
    notes: str | None = None
    added_by: str
    created_at: datetime


class OrganizerBrief(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    full_name: str
    email: str
    organization_name: str | None = None
