from datetime import datetime
from pydantic import BaseModel, ConfigDict, Field


class TagOptionResponse(BaseModel):
    slug: str
    label: str
    categories: list[str] = Field(default_factory=list)


class CategoryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    slug: str
    name: str
    description: str | None = None
    display_order: int
    upcoming_event_count: int = 0
    suggested_tags: list[TagOptionResponse] = Field(default_factory=list)


class MainTabResponse(BaseModel):
    slug: str
    name: str
    description: str
    enabled: bool = True
    locked_reason: str | None = None


class SubTabResponse(BaseModel):
    slug: str
    name: str
    description: str | None = None
    upcoming_event_count: int = 0
    suggested_tags: list[TagOptionResponse] = Field(default_factory=list)


class NavigationResponse(BaseModel):
    main_tabs: list[MainTabResponse]
    event_sub_tabs: list[SubTabResponse]
    predefined_tags: list[TagOptionResponse]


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
