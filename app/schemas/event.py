from datetime import datetime
import re
from urllib.parse import urlparse

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.core.constants import validate_predefined_tags
from app.core.time_utils import ensure_utc
from app.models.engagement import RegistrationStatus
from app.models.event import EventStatus
from app.schemas.category import CategoryBrief, PaginationMeta, TagOptionResponse
from app.schemas.user import OrganizerBrief

PHONE_RE = re.compile(r"^[+0-9()\-\s]{7,25}$")
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def _validate_http_url(url: str) -> str:
    cleaned = url.strip()
    parsed = urlparse(cleaned)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise ValueError("URL must be a valid http:// or https:// address.")
    return cleaned


def _validate_cover_url(url: str | None) -> str | None:
    if url is None:
        return None
    cleaned = url.strip()
    if not cleaned:
        return None
    if cleaned.startswith("/uploads/"):
        if ".." in cleaned or "\\" in cleaned:
            raise ValueError("Invalid upload path.")
        return cleaned
    return _validate_http_url(cleaned)


class EventLinkInput(BaseModel):
    label: str = Field(..., min_length=1, max_length=80, examples=["GitHub Repository"])
    url: str = Field(..., max_length=1024, examples=["https://github.com/campusflow/workshop"])

    @field_validator("label")
    @classmethod
    def strip_label(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Link label cannot be empty.")
        return cleaned

    @field_validator("url")
    @classmethod
    def validate_url(cls, value: str) -> str:
        return _validate_http_url(value)


class EventLinkResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    label: str
    url: str
    position: int


class EventCreateRequest(BaseModel):
    title: str = Field(..., min_length=3, max_length=120)
    short_description: str = Field(
        ...,
        min_length=1,
        max_length=200,
        description="Concise summary shown on discovery cards (max 200 characters).",
    )
    long_description: str | None = Field(
        default=None,
        max_length=10000,
        description="Optional detailed description, agenda, prerequisites, etc.",
    )
    category_slug: str = Field(..., examples=["workshop"])
    event_start_at: datetime
    event_end_at: datetime | None = None
    registration_deadline: datetime | None = None

    cover_image_url: str | None = Field(
        default=None,
        max_length=512,
        description="URL or uploaded /uploads/... path for the banner image at the top of the event.",
    )
    links: list[EventLinkInput] = Field(
        default_factory=list,
        max_length=15,
        description="Separate links section for website, slides, repo, Discord, etc.",
    )
    contact_email: str | None = Field(default=None, max_length=255)
    contact_phone: str | None = Field(default=None, max_length=32)

    venue: str | None = Field(default=None, max_length=200, examples=["SJT 423"])
    organization_name: str | None = Field(default=None, max_length=150)
    tags: list[str] = Field(
        default_factory=list,
        max_length=12,
        description="Predefined topic/search tags from GET /api/v1/tags.",
    )
    capacity: int | None = Field(default=None, ge=1, le=50000)
    waitlist_enabled: bool = True
    publish_now: bool = Field(
        default=False,
        description="If true, publish immediately; otherwise save as a draft.",
    )

    @field_validator("title", "short_description")
    @classmethod
    def strip_required(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Field cannot be blank.")
        return cleaned

    @field_validator("long_description", "venue", "organization_name")
    @classmethod
    def strip_optional_text(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None

    @field_validator("category_slug")
    @classmethod
    def normalize_category(cls, value: str) -> str:
        return value.strip().lower()

    @field_validator("cover_image_url")
    @classmethod
    def validate_cover(cls, value: str | None) -> str | None:
        return _validate_cover_url(value)

    @field_validator("contact_email")
    @classmethod
    def validate_contact_email(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip().lower()
        if not cleaned:
            return None
        if not EMAIL_RE.match(cleaned):
            raise ValueError("Invalid contact email format.")
        return cleaned

    @field_validator("contact_phone")
    @classmethod
    def validate_contact_phone(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        if not cleaned:
            return None
        if not PHONE_RE.match(cleaned):
            raise ValueError("Invalid contact phone number format.")
        return cleaned

    @field_validator("tags")
    @classmethod
    def clean_tags(cls, values: list[str]) -> list[str]:
        return validate_predefined_tags(values)

    @model_validator(mode="after")
    def validate_dates_and_publish(self) -> "EventCreateRequest":
        start = ensure_utc(self.event_start_at)
        end = ensure_utc(self.event_end_at)
        deadline = ensure_utc(self.registration_deadline)
        self.event_start_at = start  # type: ignore[assignment]
        self.event_end_at = end
        self.registration_deadline = deadline

        if end is not None and start is not None and end <= start:
            raise ValueError("event_end_at must be after event_start_at.")
        if deadline is not None and start is not None and deadline > start:
            raise ValueError("registration_deadline must be on or before event_start_at.")
        if self.publish_now and not (self.contact_email or self.contact_phone):
            raise ValueError("At least one contact detail (email or phone) is required to publish.")
        return self


class EventUpdateRequest(BaseModel):
    title: str | None = Field(default=None, min_length=3, max_length=120)
    short_description: str | None = Field(default=None, min_length=1, max_length=200)
    long_description: str | None = Field(default=None, max_length=10000)
    category_slug: str | None = None
    event_start_at: datetime | None = None
    event_end_at: datetime | None = None
    registration_deadline: datetime | None = None
    cover_image_url: str | None = Field(default=None, max_length=512)
    links: list[EventLinkInput] | None = Field(default=None, max_length=15)
    contact_email: str | None = Field(default=None, max_length=255)
    contact_phone: str | None = Field(default=None, max_length=32)
    venue: str | None = Field(default=None, max_length=200)
    organization_name: str | None = Field(default=None, max_length=150)
    tags: list[str] | None = Field(default=None, max_length=12)
    capacity: int | None = Field(default=None, ge=1, le=50000)
    waitlist_enabled: bool | None = None

    @field_validator("category_slug")
    @classmethod
    def normalize_category(cls, value: str | None) -> str | None:
        return value.strip().lower() if value is not None else None

    @field_validator("cover_image_url")
    @classmethod
    def validate_cover(cls, value: str | None) -> str | None:
        return _validate_cover_url(value)

    @field_validator("contact_email")
    @classmethod
    def validate_contact_email(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip().lower()
        if not cleaned:
            return None
        if not EMAIL_RE.match(cleaned):
            raise ValueError("Invalid contact email format.")
        return cleaned

    @field_validator("contact_phone")
    @classmethod
    def validate_contact_phone(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        if not cleaned:
            return None
        if not PHONE_RE.match(cleaned):
            raise ValueError("Invalid contact phone number format.")
        return cleaned

    @field_validator("tags")
    @classmethod
    def clean_tags(cls, values: list[str] | None) -> list[str] | None:
        if values is None:
            return None
        return validate_predefined_tags(values)


class EventCancelRequest(BaseModel):
    reason: str | None = Field(default=None, max_length=500)


class EventCardResponse(BaseModel):
    """Discovery card payload matching the required CampusFlow presentation."""

    id: int
    title: str
    cover_image_url: str | None = None
    short_description: str
    event_start_at: datetime
    event_end_at: datetime | None = None
    event_time_display: str = Field(
        ...,
        description="Formatted local date/time string ready to render in bold on event cards.",
    )
    category: CategoryBrief
    venue: str | None = None
    organization_name: str | None = None
    tags: list[str] = Field(default_factory=list)
    registration_count: int = 0
    waitlist_count: int = 0
    capacity: int | None = None
    spots_remaining: int | None = None
    is_full: bool = False
    is_saved: bool = False
    is_registered: bool = False
    my_registration_status: RegistrationStatus | None = None
    status: EventStatus
    published_at: datetime | None = None


class EventDetailResponse(EventCardResponse):
    """Expanded modal/detail window payload containing all event information."""

    long_description: str | None = None
    tag_options: list[TagOptionResponse] = Field(default_factory=list)
    links: list[EventLinkResponse] = Field(default_factory=list)
    contact_email: str | None = None
    contact_phone: str | None = None
    registration_deadline: datetime | None = None
    waitlist_enabled: bool = True
    organizer: OrganizerBrief
    saved_count: int = 0
    checked_in_count: int = 0
    my_ticket_code: str | None = None
    my_waitlist_position: int | None = None
    can_register: bool = False
    can_manage: bool = False
    cancellation_reason: str | None = None
    cancelled_at: datetime | None = None
    created_at: datetime
    updated_at: datetime


class PaginatedEventsResponse(BaseModel):
    items: list[EventCardResponse]
    meta: PaginationMeta


class ForYouFeedResponse(BaseModel):
    items: list[EventCardResponse]
    meta: PaginationMeta
    matched_categories: list[CategoryBrief] = Field(default_factory=list)
    fallback_used: bool = False
    message: str | None = None


class OrganizerSummaryResponse(BaseModel):
    total_events: int
    draft_events: int
    published_events: int
    cancelled_events: int
    completed_events: int
    total_active_registrations: int
    total_waitlisted: int
    total_checked_in: int
    total_saves: int
    check_in_rate_percent: float
