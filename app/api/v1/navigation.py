from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.deps import get_optional_user
from app.api.v1.categories import list_categories, list_predefined_tags
from app.core.constants import MAIN_TABS
from app.db.session import get_db
from app.models.user import User
from app.schemas.category import MainTabResponse, NavigationResponse, SubTabResponse

router = APIRouter(prefix="/navigation", tags=["Navigation & Tabs"])


@router.get("", response_model=NavigationResponse)
def get_navigation_schema(
    current_user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> NavigationResponse:
    """Return the 3 main tabs (Events, Publish, Profile), Event sub-tabs, and predefined tags."""
    categories = list_categories(db=db)
    total_upcoming = sum(c.upcoming_event_count for c in categories)

    main_tabs: list[MainTabResponse] = []
    for tab in MAIN_TABS:
        enabled = True
        locked_reason: str | None = None
        if tab["slug"] == "publish":
            if current_user is None:
                enabled = False
                locked_reason = "Sign in with a verified @vitstudent.ac.in organizer account to publish events."
            elif not current_user.is_verified_organizer:
                enabled = False
                locked_reason = (
                    f"Organizer verification required (current status: "
                    f"{current_user.organizer_verification_status.value})."
                )
        elif tab["slug"] == "profile" and current_user is None:
            enabled = False
            locked_reason = "Sign in to view and configure your profile."

        main_tabs.append(
            MainTabResponse(
                slug=tab["slug"],
                name=tab["name"],
                description=tab["description"],
                enabled=enabled,
                locked_reason=locked_reason,
            )
        )

    event_sub_tabs = [
        SubTabResponse(
            slug="for-you",
            name="For You",
            description="Upcoming events matching your selected interests, ranked by most registered first.",
            upcoming_event_count=total_upcoming,
            suggested_tags=[],
        )
    ] + [
        SubTabResponse(
            slug=cat.slug,
            name=cat.name,
            description=cat.description,
            upcoming_event_count=cat.upcoming_event_count,
            suggested_tags=cat.suggested_tags,
        )
        for cat in categories
    ]

    return NavigationResponse(
        main_tabs=main_tabs,
        event_sub_tabs=event_sub_tabs,
        predefined_tags=list_predefined_tags(category=None),
    )
