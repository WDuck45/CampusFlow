from datetime import datetime
from pydantic import BaseModel, ConfigDict


class CategoryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    slug: str
    name: str
    description: str | None = None
    display_order: int
    upcoming_event_count: int = 0


class PaginationMeta(BaseModel):
    page: int
    page_size: int
    total: int
    total_pages: int
    has_next: bool
    has_prev: bool


class MessageResponse(BaseModel):
    message: str
    detail: str | None = None


class CategoryBrief(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    slug: str
    name: str


class TimestampedModel(BaseModel):
    created_at: datetime
    updated_at: datetime
