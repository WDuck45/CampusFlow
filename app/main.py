from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, HTTPException, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.api.v1.router import api_router
from app.core.config import get_settings
from app.db.base import Base
from app.db.session import engine, get_db
from app import models as _models  # noqa: F401 - ensure all ORM models are registered

OPENAPI_TAGS = [
    {"name": "Meta", "description": "Service metadata and database health checks."},
    {"name": "Navigation & Tabs", "description": "3 main tabs (Events, Publish, Profile), 5 event sub-tabs, and predefined tags."},
    {"name": "Authentication", "description": "VIT-domain email/password signup, login, and Google OAuth 2.0 / OIDC sign-in."},
    {"name": "Profile Tab", "description": "Unified Profile view: name (auto-extracted from email), email, branch, year of study, interests, and past events."},
    {"name": "Users", "description": "Account updates, interest preferences, bookmarks, registrations, past events, and organizer requests."},
    {"name": "Admin & External Verification", "description": "External organizer confirmation queue and pre-approved chapter allowlist."},
    {"name": "Categories, Sub-Tabs & Predefined Tags", "description": "Event sub-tab categories and curated tag taxonomy."},
    {"name": "Events & Discovery", "description": "For You personalized ranking, tab/tag/search discovery, detail window, drafts, publishing, cover uploads, links, and bookmarks."},
    {"name": "Registrations & Participants", "description": "Event registration, FIFO waitlist auto-promotion, check-in, participant search, and CSV export."},
    {"name": "Organizer Dashboard", "description": "Organizer event listing and analytics summary."},
]


def create_app() -> FastAPI:
    cfg = get_settings()

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        cfg.upload_path.mkdir(parents=True, exist_ok=True)
        if cfg.AUTO_CREATE_TABLES:
            Base.metadata.create_all(bind=engine)
        yield

    application = FastAPI(
        title=cfg.APP_NAME,
        version="1.0.0",
        description=(
            "Backend API for **CampusFlow** at VIT Vellore — event discovery, personalized "
            "'For You' recommendations, predefined tags, bookmarks, `@vitstudent.ac.in` Google Sign-In, "
            "externally verified organizer publishing, capacity & FIFO waitlist management, "
            "attendance check-in, unified Profile tab, and CSV participant export."
        ),
        openapi_tags=OPENAPI_TAGS,
        lifespan=lifespan,
    )

    if cfg.cors_origins_list:
        application.add_middleware(
            CORSMiddleware,
            allow_origins=cfg.cors_origins_list,
            allow_credentials=True,
            allow_methods=["*"],
            allow_headers=["*"],
        )

    cfg.upload_path.mkdir(parents=True, exist_ok=True)
    application.mount(
        "/uploads",
        StaticFiles(directory=str(cfg.upload_path)),
        name="uploads",
    )

    application.include_router(api_router, prefix=cfg.API_V1_PREFIX)

    @application.get("/", tags=["Meta"])
    def root() -> dict[str, str]:
        return {
            "service": cfg.APP_NAME,
            "docs": "/docs",
            "health": "/health",
            "api_prefix": cfg.API_V1_PREFIX,
        }

    @application.get("/health", tags=["Meta"])
    def health(db: Session = Depends(get_db)) -> dict[str, str]:
        try:
            db.execute(text("SELECT 1"))
        except Exception as exc:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail=f"Database unreachable: {exc}",
            )
        return {"status": "ok", "database": "connected"}

    return application


app = create_app()
