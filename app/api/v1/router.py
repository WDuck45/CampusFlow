from fastapi import APIRouter

from app.api.v1 import (
    admin,
    auth,
    categories,
    events,
    navigation,
    organizer,
    profile,
    registrations,
    users,
)

api_router = APIRouter()
api_router.include_router(navigation.router)
api_router.include_router(auth.router)
api_router.include_router(profile.router)
api_router.include_router(users.router)
api_router.include_router(admin.router)
api_router.include_router(categories.router)
api_router.include_router(events.router)
api_router.include_router(organizer.router)
api_router.include_router(registrations.router)
