from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.core.security import normalize_and_validate_vit_email
from app.models.engagement import RegistrationStatus
from app.models.event import EventStatus
from app.models.user import OrganizerVerificationStatus, UserRole
from app.schemas.category import CategoryBrief


class UserProfileResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    email: str
    full_name: str
    extracted_name_from_email: str
    auth_provider: str = "local"
    avatar_url: str | None = None
    branch: str | None = None
    year_of_study: int | None = None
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
    branch: str | None = Field(default=None, max_length=100)
    year_of_study: int | None = Field(default=None, ge=1, le=5)
    reg_number: str | None = Field(default=None, max_length=32)
    phone: str | None = Field(default=None, max_length=32)
    organization_name: str | None = Field(default=None, max_length=150)

    @field_validator("full_name", "branch", "reg_number", "phone", "organization_name")
    @classmethod
    def strip_optional(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None


class ProfileUpdateRequest(UserUpdateRequest):
    """Unified Profile tab update payload (supports updating interests inline too)."""

    interest_categories: list[str] | None = Field(
        default=None,
        description="Optional replacement list of sub-tab category slugs.",
    )

    @field_validator("interest_categories")
    @classmethod
    def normalize_interests(cls, values: list[str] | None) -> list[str] | None:
        if values is None:
            return None
        seen: set[str] = set()
        result: list[str] = []
        for raw in values:
            slug = raw.strip().lower()
            if slug and slug not in seen:
                seen.add(slug)
                result.append(slug)
        return result


class PastEventRecordResponse(BaseModel):
    event_id: int
    title: str
    cover_image_url: str | None = None
    short_description: str
    event_start_at: datetime
    event_end_at: datetime | None = None
    event_time_display: str
    category: CategoryBrief
    venue: str | None = None
    organization_name: str | None = None
    event_status: EventStatus
    registration_status: RegistrationStatus
    ticket_code: str
    attended: bool
    registered_at: datetime
    checked_in_at: datetime | None = None


class ProfileTabResponse(BaseModel):
    """Complete Profile tab response with all 6 requested fields plus organizer status."""

    name: str
    extracted_name_from_email: str
    email: str
    auth_provider: str = "local"
    avatar_url: str | None = None
    branch: str | None = None
    year_of_study: int | None = None
    reg_number: str | None = None
    phone: str | None = None
    role: UserRole
    organization_name: str | None = None
    organizer_verification_status: OrganizerVerificationStatus
    is_verified_organizer: bool
    interests: list[CategoryBrief] = Field(default_factory=list)
    past_events: list[PastEventRecordResponse] = Field(default_factory=list)
    past_events_count: int = 0
    attended_events_count: int = 0
    saved_events_count: int = 0
    upcoming_registrations_count: int = 0


class UpdateInterestsRequest(BaseModel):
    interest_categories: list[str] = Field(
        ...,
        description="List of sub-tab category slugs to use for 'For You' recommendations.",
        examples=[["workshop", "technical"]],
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
