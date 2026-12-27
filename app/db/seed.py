"""Idempotent seed script for local development and demos.

Run with:
    python -m app.db.seed
"""

from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.security import generate_ticket_code, hash_password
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

DEFAULT_CATEGORIES = [
    ("technical", "Technical", "Coding talks, systems deep-dives, AI/ML, and engineering events.", 1),
    ("workshop", "Workshop", "Hands-on guided sessions to build real skills and projects.", 2),
    ("hackathon", "Hackathon", "Team sprints, buildathons, and overnight product challenges.", 3),
    ("seminar", "Seminar", "Guest lectures, research colloquiums, and career panels.", 4),
    ("cultural", "Cultural", "Music, dance, drama, arts, and club fests across campus.", 5),
    ("sports", "Sports", "Tournaments, fitness drives, and inter-hostel leagues.", 6),
    ("other", "Other", "Community meetups, orientations, and general campus announcements.", 99),
]


def seed_categories(db: Session) -> dict[str, Category]:
    by_slug: dict[str, Category] = {}
    for slug, name, description, order in DEFAULT_CATEGORIES:
        cat = db.scalar(select(Category).where(Category.slug == slug))
        if cat is None:
            cat = Category(slug=slug, name=name, description=description, display_order=order)
            db.add(cat)
            db.flush()
        by_slug[slug] = cat
    return by_slug


def _get_or_create_user(
    db: Session,
    *,
    email: str,
    password: str,
    full_name: str,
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
        return user
    user = User(
        email=email,
        password_hash=hash_password(password),
        full_name=full_name,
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
        published_at=utcnow() if status == EventStatus.PUBLISHED else None,
    )
    db.add(event)
    db.flush()
    for idx, (label, url) in enumerate(links):
        db.add(EventLink(event_id=event.id, label=label, url=url, position=idx))
    return event


def _ensure_registration(db: Session, event: Event, user: User) -> None:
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
                status=RegistrationStatus.REGISTERED,
                ticket_code=generate_ticket_code(),
            )
        )


def seed_all() -> None:
    settings = get_settings()
    Base.metadata.create_all(bind=engine)
    with SessionLocal() as db:
        categories = seed_categories(db)

        # External organizer allowlist entry for Aiden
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
            full_name="Harshil Patel",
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
                reg_number=f"25BCE0{100 + i}",
                role=UserRole.STUDENT,
            )
            for i, name in enumerate(
                ["Ananya Rao", "Rohan Kulkarni", "Meera Iyer", "Kabir Mehta"], start=1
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
            tags=["python", "fastapi", "backend"],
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
            tags=["ai", "ml", "rag"],
            links=[("Slides Preview", "https://example.com/rag-slides")],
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
            tags=["git", "opensource", "beginners"],
            links=[("Git Cheatsheet", "https://education.github.com/git-cheat-sheet-education.pdf")],
        )

        ev_meetup = _ensure_event(
            db,
            organizer=aiden,
            category=categories["other"],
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
            tags=["networking", "freshers"],
            links=[],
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
            tags=["docker", "devops"],
            links=[],
            status=EventStatus.DRAFT,
        )

        # Populate registrations so Popular / For You ordering is immediately visible
        for student in extra_students:
            _ensure_registration(db, ev_fastapi, student)  # 4 registrations
        for student in extra_students[:3]:
            _ensure_registration(db, ev_llm, student)  # 3 registrations
        for student in extra_students[:1]:
            _ensure_registration(db, ev_git, student)  # 1 registration
        for student in extra_students[:2]:
            _ensure_registration(db, ev_meetup, student)  # 2 registrations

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
