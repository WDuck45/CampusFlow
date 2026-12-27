"""Idempotent seed script for local development and demos.

Run with:
    python -m app.db.seed
"""

from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.constants import EVENT_SUBTABS
from app.core.security import extract_name_from_vit_email, generate_ticket_code, hash_password
from app.core.time_utils import utcnow
from app.db.base import Base
from app.db.session import SessionLocal, engine
from app.models import (
    ApprovedOrganizer,
    Category,
    Event,
    EventLink,
    EventStatus,
    OrganizerVerificationStatus,
    Registration,
    RegistrationStatus,
    SavedEvent,
    User,
    UserInterest,
    UserRole,
)

LEGACY_CATEGORY_MAP = {
    "other": "others",
    "seminar": "others",
    "cultural": "others",
    "sports": "others",
}


def seed_categories(db: Session) -> dict[str, Category]:
    """Ensure the 5 canonical sub-tabs exist and remap any legacy category slugs to 'others'."""
    by_slug: dict[str, Category] = {}
    for tab in EVENT_SUBTABS:
        cat = db.scalar(select(Category).where(Category.slug == tab["slug"]))
        if cat is None:
            cat = Category(
                slug=tab["slug"],
                name=tab["name"],
                description=tab["description"],
                display_order=tab["display_order"],
            )
            db.add(cat)
            db.flush()
        else:
            cat.name = tab["name"]
            cat.description = tab["description"]
            cat.display_order = tab["display_order"]
        by_slug[tab["slug"]] = cat

    others_cat = by_slug["others"]
    for old_slug, new_slug in LEGACY_CATEGORY_MAP.items():
        old_cat = db.scalar(select(Category).where(Category.slug == old_slug))
        if old_cat is None:
            continue
        target_cat = by_slug[new_slug] if new_slug in by_slug else others_cat
        for ev in db.scalars(select(Event).where(Event.category_id == old_cat.id)).all():
            ev.category_id = target_cat.id
        for ui in db.scalars(select(UserInterest).where(UserInterest.category_id == old_cat.id)).all():
            dup = db.scalar(
                select(UserInterest).where(
                    UserInterest.user_id == ui.user_id,
                    UserInterest.category_id == target_cat.id,
                )
            )
            if dup is None:
                ui.category_id = target_cat.id
            else:
                db.delete(ui)
        db.flush()
        db.delete(old_cat)

    return by_slug


def _get_or_create_user(
    db: Session,
    *,
    email: str,
    password: str,
    full_name: str | None = None,
    branch: str | None = None,
    year_of_study: int | None = None,
    role: UserRole,
    reg_number: str | None = None,
    phone: str | None = None,
    organization_name: str | None = None,
    verification_status: OrganizerVerificationStatus = OrganizerVerificationStatus.NOT_REQUESTED,
    verified_by: str | None = None,
    proof_note: str | None = None,
) -> User:
    user = db.scalar(select(User).where(User.email == email))
    if user is not None:
        if user.branch is None and branch is not None:
            user.branch = branch
        if user.year_of_study is None and year_of_study is not None:
            user.year_of_study = year_of_study
        return user
    user = User(
        email=email,
        password_hash=hash_password(password),
        full_name=full_name or extract_name_from_vit_email(email),
        branch=branch,
        year_of_study=year_of_study,
        reg_number=reg_number,
        phone=phone,
        role=role,
        organization_name=organization_name,
        organizer_verification_status=verification_status,
        organizer_verified_at=utcnow() if verification_status == OrganizerVerificationStatus.APPROVED else None,
        organizer_verified_by=verified_by,
        organizer_proof_note=proof_note,
    )
    db.add(user)
    db.flush()
    return user


def _ensure_interest(db: Session, user: User, category: Category) -> None:
    exists = db.scalar(
        select(UserInterest).where(
            UserInterest.user_id == user.id, UserInterest.category_id == category.id
        )
    )
    if exists is None:
        db.add(UserInterest(user_id=user.id, category_id=category.id))


def _ensure_event(
    db: Session,
    *,
    organizer: User,
    category: Category,
    title: str,
    short_description: str,
    long_description: str | None,
    start_offset_days: int,
    start_hour_utc: int,
    duration_hours: int,
    venue: str,
    cover_image_url: str,
    contact_email: str,
    contact_phone: str | None,
    capacity: int | None,
    tags: list[str],
    links: list[tuple[str, str]],
    status: EventStatus = EventStatus.PUBLISHED,
) -> Event:
    existing = db.scalar(select(Event).where(Event.title == title))
    if existing is not None:
        # Keep seeded tags aligned with predefined tag catalog
        if not existing.tags or any(t not in tags for t in existing.tags):
            existing.tags = tags
        return existing

    base_day = (utcnow() + timedelta(days=start_offset_days)).replace(
        hour=start_hour_utc, minute=0, second=0, microsecond=0
    )
    event = Event(
        organizer_id=organizer.id,
        category_id=category.id,
        title=title,
        short_description=short_description,
        long_description=long_description,
        event_start_at=base_day,
        event_end_at=base_day + timedelta(hours=duration_hours),
        registration_deadline=base_day - timedelta(hours=2),
        venue=venue,
        organization_name=organizer.organization_name,
        cover_image_url=cover_image_url,
        contact_email=contact_email,
        contact_phone=contact_phone,
        capacity=capacity,
        waitlist_enabled=True,
        tags=tags,
        status=status,
        published_at=utcnow() if status in (EventStatus.PUBLISHED, EventStatus.COMPLETED) else None,
    )
    db.add(event)
    db.flush()
    for idx, (label, url) in enumerate(links):
        db.add(EventLink(event_id=event.id, label=label, url=url, position=idx))
    return event


def _ensure_registration(
    db: Session,
    event: Event,
    user: User,
    *,
    status: RegistrationStatus = RegistrationStatus.REGISTERED,
) -> None:
    exists = db.scalar(
        select(Registration).where(
            Registration.event_id == event.id, Registration.user_id == user.id
        )
    )
    if exists is None:
        db.add(
            Registration(
                event_id=event.id,
                user_id=user.id,
                status=status,
                ticket_code=generate_ticket_code(),
                checked_in_at=utcnow() - timedelta(days=10) if status == RegistrationStatus.CHECKED_IN else None,
            )
        )


def seed_all() -> None:
    settings = get_settings()
    Base.metadata.create_all(bind=engine)
    with SessionLocal() as db:
        categories = seed_categories(db)

        aiden_email = "aiden.sharma2023@vitstudent.ac.in"
        if db.scalar(select(ApprovedOrganizer).where(ApprovedOrganizer.email == aiden_email)) is None:
            db.add(
                ApprovedOrganizer(
                    email=aiden_email,
                    organization_name="IEEE-VIT Student Chapter",
                    notes="Verified chapter lead for 2026-27 academic year.",
                    added_by="seed",
                )
            )

        _get_or_create_user(
            db,
            email=settings.SEED_ADMIN_EMAIL.lower(),
            password=settings.SEED_ADMIN_PASSWORD,
            full_name="CampusFlow Admin",
            branch="CSE",
            year_of_study=4,
            role=UserRole.ADMIN,
            organization_name="CampusFlow Core Team",
            verification_status=OrganizerVerificationStatus.APPROVED,
            verified_by="seed",
        )

        aiden = _get_or_create_user(
            db,
            email=aiden_email,
            password="Organizer123!",
            full_name="Aiden Sharma",
            branch="CSE",
            year_of_study=4,
            reg_number="23BCE0412",
            phone="+91-9876543210",
            role=UserRole.ORGANIZER,
            organization_name="IEEE-VIT Student Chapter",
            verification_status=OrganizerVerificationStatus.APPROVED,
            verified_by="external_allowlist",
        )

        _get_or_create_user(
            db,
            email="priya.nair2024@vitstudent.ac.in",
            password="Organizer123!",
            full_name="Priya Nair",
            branch="MECH",
            year_of_study=3,
            reg_number="24BME0218",
            role=UserRole.ORGANIZER,
            organization_name="Robotics Club VIT",
            verification_status=OrganizerVerificationStatus.PENDING,
            proof_note="Faculty coordinator approval email submitted.",
        )

        harshil = _get_or_create_user(
            db,
            email="harshil.patel2026@vitstudent.ac.in",
            password="Student123!",
            branch="CSE",
            year_of_study=1,
            reg_number="26BCE0119",
            role=UserRole.STUDENT,
        )
        _ensure_interest(db, harshil, categories["workshop"])
        _ensure_interest(db, harshil, categories["technical"])

        extra_students = [
            _get_or_create_user(
                db,
                email=f"student{i}@vitstudent.ac.in",
                password="Student123!",
                full_name=name,
                branch=branch,
                year_of_study=year,
                reg_number=f"25BCE0{100 + i}",
                role=UserRole.STUDENT,
            )
            for i, (name, branch, year) in enumerate(
                [
                    ("Ananya Rao", "CSE", 2),
                    ("Rohan Kulkarni", "ECE", 2),
                    ("Meera Iyer", "IT", 3),
                    ("Kabir Mehta", "CSE", 2),
                ],
                start=1,
            )
        ]

        ev_fastapi = _ensure_event(
            db,
            organizer=aiden,
            category=categories["workshop"],
            title="Build Production APIs with FastAPI",
            short_description="Hands-on Python backend workshop covering REST design, auth, SQLAlchemy, and deployment.",
            long_description=(
                "Bring your laptop and build a complete API from scratch. We will cover FastAPI routing, "
                "Pydantic validation, JWT authentication, database modeling, and automated testing with pytest."
            ),
            start_offset_days=4,
            start_hour_utc=5,
            duration_hours=3,
            venue="SJT 423",
            cover_image_url="https://images.unsplash.com/photo-1555066931-4365d14bab8c?w=1200",
            contact_email="events@ieeevit.org",
            contact_phone="+91-9876543210",
            capacity=60,
            tags=["python", "web-dev", "cloud"],
            links=[
                ("Starter Repo", "https://github.com/ieee-vit/fastapi-workshop"),
                ("Chapter Website", "https://ieeevit.org"),
            ],
        )

        ev_llm = _ensure_event(
            db,
            organizer=aiden,
            category=categories["technical"],
            title="Applied AI & RAG Systems Talk",
            short_description="Learn how modern retrieval-augmented generation pipelines work in production apps.",
            long_description=(
                "Deep dive into embeddings, vector indexes, evaluation strategies, and latency trade-offs "
                "with live demos tailored for hackathon teams."
            ),
            start_offset_days=6,
            start_hour_utc=9,
            duration_hours=2,
            venue="Anna Auditorium",
            cover_image_url="https://images.unsplash.com/photo-1677442136019-21780ecad995?w=1200",
            contact_email="events@ieeevit.org",
            contact_phone=None,
            capacity=200,
            tags=["ai-ml", "data-science", "systems"],
            links=[("Slides Preview", "https://example.com/rag-slides")],
        )

        ev_hack = _ensure_event(
            db,
            organizer=aiden,
            category=categories["hackathon"],
            title="VIT BuildSprint 24H Hackathon",
            short_description="Overnight team hackathon focused on AI, FinTech, and open-innovation prototypes.",
            long_description=(
                "Form teams of 2-4 students and ship a working prototype in 24 hours. Mentors from alumni "
                "startups will review architectures overnight, with prizes across three tracks."
            ),
            start_offset_days=9,
            start_hour_utc=12,
            duration_hours=24,
            venue="Anna Auditorium",
            cover_image_url="https://images.unsplash.com/photo-1504384308090-c894fdcc538d?w=1200",
            contact_email="buildsprint@ieeevit.org",
            contact_phone="+91-9876543210",
            capacity=240,
            tags=["team-event", "overnight", "fintech", "ai-ml", "prizes"],
            links=[("Problem Tracks", "https://example.com/buildsprint-tracks")],
        )

        ev_finance = _ensure_event(
            db,
            organizer=aiden,
            category=categories["finance"],
            title="FinTech & Quant Investing Primer",
            short_description="Intro to algorithmic markets, startup valuation, and personal finance for engineers.",
            long_description=(
                "Explore how software engineers contribute to modern quantitative finance and FinTech products, "
                "followed by a live portfolio case study."
            ),
            start_offset_days=7,
            start_hour_utc=10,
            duration_hours=2,
            venue="TT Gallery 2",
            cover_image_url="https://images.unsplash.com/photo-1611974789855-9c2a0a7236a3?w=1200",
            contact_email="finance@vitcampusflow.in",
            contact_phone=None,
            capacity=120,
            tags=["fintech", "investing", "quant", "personal-finance"],
            links=[("Case Study PDF", "https://example.com/quant-primer")],
        )

        ev_git = _ensure_event(
            db,
            organizer=aiden,
            category=categories["workshop"],
            title="Git & Open Source Kickstart",
            short_description="First-year friendly session on branches, pull requests, and contributing to open source.",
            long_description=None,
            start_offset_days=8,
            start_hour_utc=11,
            duration_hours=2,
            venue="TT Gallery 1",
            cover_image_url="https://images.unsplash.com/photo-1618401471353-b98afee0b2eb?w=1200",
            contact_email="events@ieeevit.org",
            contact_phone="+91-9876543210",
            capacity=80,
            tags=["git", "beginners"],
            links=[("Git Cheatsheet", "https://education.github.com/git-cheat-sheet-education.pdf")],
        )

        ev_meetup = _ensure_event(
            db,
            organizer=aiden,
            category=categories["others"],
            title="Freshers Tech Community Mixer",
            short_description="Meet senior mentors, explore campus clubs, and find your first project team.",
            long_description="Casual evening mixer with Q&A booths from technical and design communities.",
            start_offset_days=10,
            start_hour_utc=12,
            duration_hours=2,
            venue="Greenos Lawn",
            cover_image_url="https://images.unsplash.com/photo-1523580494863-6f3031224c94?w=1200",
            contact_email="community@vitcampusflow.in",
            contact_phone=None,
            capacity=None,
            tags=["networking", "community"],
            links=[],
        )

        ev_past = _ensure_event(
            db,
            organizer=aiden,
            category=categories["workshop"],
            title="Linux & CLI Productivity Bootcamp",
            short_description="Completed hands-on intro to shell scripting, SSH, and developer tooling.",
            long_description="Past orientation bootcamp for first-year CSE and IT students.",
            start_offset_days=-10,
            start_hour_utc=6,
            duration_hours=2,
            venue="SJT 305",
            cover_image_url="https://images.unsplash.com/photo-1629654297299-c8506221ca97?w=1200",
            contact_email="events@ieeevit.org",
            contact_phone="+91-9876543210",
            capacity=60,
            tags=["beginners", "cloud"],
            links=[],
            status=EventStatus.COMPLETED,
        )

        _ensure_event(
            db,
            organizer=aiden,
            category=categories["workshop"],
            title="Docker & Cloud Deployments (Draft)",
            short_description="Containerize Python services and ship them to cloud platforms cleanly.",
            long_description="Draft workshop pending room confirmation.",
            start_offset_days=14,
            start_hour_utc=6,
            duration_hours=3,
            venue="TBD",
            cover_image_url="https://images.unsplash.com/photo-1605745341112-85968b19335b?w=1200",
            contact_email="events@ieeevit.org",
            contact_phone=None,
            capacity=50,
            tags=["cloud", "python"],
            links=[],
            status=EventStatus.DRAFT,
        )

        for student in extra_students:
            _ensure_registration(db, ev_fastapi, student)
        for student in extra_students[:3]:
            _ensure_registration(db, ev_llm, student)
        for student in extra_students[:2]:
            _ensure_registration(db, ev_hack, student)
        for student in extra_students[:2]:
            _ensure_registration(db, ev_finance, student)
        for student in extra_students[:1]:
            _ensure_registration(db, ev_git, student)
        for student in extra_students[:2]:
            _ensure_registration(db, ev_meetup, student)

        # Past event attendance record for Harshil's Profile tab
        _ensure_registration(db, ev_past, harshil, status=RegistrationStatus.CHECKED_IN)

        if (
            db.scalar(
                select(SavedEvent).where(
                    SavedEvent.user_id == harshil.id, SavedEvent.event_id == ev_git.id
                )
            )
            is None
        ):
            db.add(SavedEvent(user_id=harshil.id, event_id=ev_git.id))

        db.commit()
    print("Seed completed successfully.")


if __name__ == "__main__":
    seed_all()
