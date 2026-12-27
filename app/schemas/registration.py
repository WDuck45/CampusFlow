from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from app.models.engagement import RegistrationStatus
from app.schemas.category import PaginationMeta
from app.schemas.event import EventCardResponse


class RegisterForEventRequest(BaseModel):
    note: str | None = Field(default=None, max_length=300)


class CheckInByCodeRequest(BaseModel):
    ticket_code: str = Field(..., min_length=3, max_length=20)


class ParticipantUserBrief(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    full_name: str
    email: str
    reg_number: str | None = None
    phone: str | None = None


class RegistrationResponse(BaseModel):
    id: int
    event_id: int
    user_id: int
    status: RegistrationStatus
    ticket_code: str
    note: str | None = None
    waitlist_position: int | None = None
    registered_at: datetime
    promoted_from_waitlist_at: datetime | None = None
    checked_in_at: datetime | None = None
    cancelled_at: datetime | None = None


class MyRegistrationResponse(RegistrationResponse):
    event: EventCardResponse


class ParticipantResponse(RegistrationResponse):
    user: ParticipantUserBrief


class RegistrationSummaryCounts(BaseModel):
    registered: int = 0
    checked_in: int = 0
    waitlisted: int = 0
    cancelled: int = 0
    active_total: int = 0


class PaginatedParticipantsResponse(BaseModel):
    event_id: int
    event_title: str
    capacity: int | None = None
    counts: RegistrationSummaryCounts
    items: list[ParticipantResponse]
    meta: PaginationMeta


class CancelRegistrationResponse(BaseModel):
    message: str
    cancelled_registration_id: int
    promoted_registration_id: int | None = None
    promoted_user_email: str | None = None
