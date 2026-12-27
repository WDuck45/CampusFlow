from datetime import datetime
from enum import Enum

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    Enum as SAEnum,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.time_utils import utcnow
from app.db.base import Base


class UserRole(str, Enum):
    STUDENT = "student"
    ORGANIZER = "organizer"
    ADMIN = "admin"


class OrganizerVerificationStatus(str, Enum):
    NOT_REQUESTED = "not_requested"
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"


class User(Base):
    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint(
            "year_of_study IS NULL OR (year_of_study >= 1 AND year_of_study <= 5)",
            name="ck_user_year_of_study_range",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    email: Mapped[str] = mapped_column(String(255), unique=True, nullable=False, index=True)
    password_hash: Mapped[str | None] = mapped_column(String(255), nullable=True)
    auth_provider: Mapped[str] = mapped_column(String(20), nullable=False, default="local")
    google_sub: Mapped[str | None] = mapped_column(String(255), unique=True, nullable=True, index=True)
    avatar_url: Mapped[str | None] = mapped_column(String(512), nullable=True)
    full_name: Mapped[str] = mapped_column(String(120), nullable=False)
    branch: Mapped[str | None] = mapped_column(String(100), nullable=True)
    year_of_study: Mapped[int | None] = mapped_column(Integer, nullable=True)
    reg_number: Mapped[str | None] = mapped_column(String(32), nullable=True, index=True)
    phone: Mapped[str | None] = mapped_column(String(32), nullable=True)

    role: Mapped[UserRole] = mapped_column(
        SAEnum(UserRole, values_callable=lambda e: [m.value for m in e], native_enum=False),
        nullable=False,
        default=UserRole.STUDENT,
    )
    organization_name: Mapped[str | None] = mapped_column(String(150), nullable=True)

    organizer_verification_status: Mapped[OrganizerVerificationStatus] = mapped_column(
        SAEnum(
            OrganizerVerificationStatus,
            values_callable=lambda e: [m.value for m in e],
            native_enum=False,
        ),
        nullable=False,
        default=OrganizerVerificationStatus.NOT_REQUESTED,
        index=True,
    )
    organizer_proof_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    organizer_verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    organizer_verified_by: Mapped[str | None] = mapped_column(String(255), nullable=True)
    organizer_rejection_reason: Mapped[str | None] = mapped_column(Text, nullable=True)

    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )

    interests: Mapped[list["UserInterest"]] = relationship(
        "UserInterest", back_populates="user", cascade="all, delete-orphan"
    )
    organized_events: Mapped[list["Event"]] = relationship(  # type: ignore[name-defined]
        "Event", back_populates="organizer"
    )
    saved_events: Mapped[list["SavedEvent"]] = relationship(  # type: ignore[name-defined]
        "SavedEvent", back_populates="user", cascade="all, delete-orphan"
    )
    registrations: Mapped[list["Registration"]] = relationship(  # type: ignore[name-defined]
        "Registration", back_populates="user", cascade="all, delete-orphan"
    )

    @property
    def is_verified_organizer(self) -> bool:
        if self.role == UserRole.ADMIN:
            return True
        return (
            self.role == UserRole.ORGANIZER
            and self.organizer_verification_status == OrganizerVerificationStatus.APPROVED
        )


class UserInterest(Base):
    __tablename__ = "user_interests"
    __table_args__ = (UniqueConstraint("user_id", "category_id", name="uq_user_interest"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    category_id: Mapped[int] = mapped_column(
        ForeignKey("categories.id", ondelete="CASCADE"), nullable=False, index=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    user: Mapped["User"] = relationship("User", back_populates="interests")
    category: Mapped["Category"] = relationship("Category", back_populates="user_interests")  # type: ignore[name-defined]


class ApprovedOrganizer(Base):
    """External allowlist representing pre-confirmed VIT club/chapter organizers."""

    __tablename__ = "approved_organizers"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    email: Mapped[str] = mapped_column(String(255), unique=True, nullable=False, index=True)
    organization_name: Mapped[str] = mapped_column(String(150), nullable=False)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    added_by: Mapped[str] = mapped_column(String(255), nullable=False, default="system")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
