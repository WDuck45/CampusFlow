from datetime import datetime, timedelta, timezone
import re
import secrets
from typing import Any
from uuid import uuid4

import bcrypt
import jwt

from app.core.config import get_settings

EMAIL_BASIC_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def normalize_and_validate_vit_email(email: str, allowed_domain: str | None = None) -> str:
    """Normalize an email address and enforce the configured VIT student domain."""
    domain = (allowed_domain or get_settings().ALLOWED_EMAIL_DOMAIN).strip().lstrip("@").lower()
    cleaned = email.strip().lower()
    if not EMAIL_BASIC_RE.match(cleaned):
        raise ValueError("Invalid email address format.")
    local_part, actual_domain = cleaned.rsplit("@", 1)
    if not local_part or actual_domain != domain:
        raise ValueError(f"Only @{domain} email addresses are allowed.")
    return cleaned


def extract_name_from_vit_email(email: str) -> str:
    """Derive a clean display name from a VIT email local part.

    Examples:
        'harshil.patel2026@vitstudent.ac.in' -> 'Harshil Patel'
        'aiden_sharma23@vitstudent.ac.in'    -> 'Aiden Sharma'
        'meera2025@vitstudent.ac.in'         -> 'Meera'
    """
    local_part = email.strip().lower().split("@", 1)[0]
    # Remove batch years / trailing numeric suffixes from each segment
    raw_parts = re.split(r"[._\-]+", local_part)
    words: list[str] = []
    for part in raw_parts:
        stripped = re.sub(r"\d+$", "", part).strip()
        stripped = re.sub(r"\d+", "", stripped).strip()
        if stripped:
            words.append(stripped.capitalize())
    return " ".join(words) if words else "VIT Student"


def hash_password(password: str) -> str:
    password_bytes = password.encode("utf-8")
    salt = bcrypt.gensalt(rounds=12)
    return bcrypt.hashpw(password_bytes, salt).decode("utf-8")


def verify_password(plain_password: str, hashed_password: str) -> bool:
    try:
        return bcrypt.checkpw(
            plain_password.encode("utf-8"),
            hashed_password.encode("utf-8"),
        )
    except ValueError:
        return False


def create_access_token(
    subject: str | int,
    extra_claims: dict[str, Any] | None = None,
    expires_minutes: int | None = None,
) -> str:
    settings = get_settings()
    now = datetime.now(timezone.utc)
    ttl = expires_minutes if expires_minutes is not None else settings.ACCESS_TOKEN_EXPIRE_MINUTES
    payload: dict[str, Any] = {
        "sub": str(subject),
        "jti": uuid4().hex,
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(minutes=ttl)).timestamp()),
    }
    if extra_claims:
        payload.update(extra_claims)
    return jwt.encode(payload, settings.SECRET_KEY, algorithm=settings.JWT_ALGORITHM)


def decode_access_token(token: str) -> dict[str, Any]:
    settings = get_settings()
    return jwt.decode(
        token,
        settings.SECRET_KEY,
        algorithms=[settings.JWT_ALGORITHM],
    )


def generate_ticket_code(prefix: str = "CF") -> str:
    """Generate a compact human-readable registration ticket code, e.g. CF-8A2F91C3."""
    return f"{prefix}-{secrets.token_hex(4).upper()}"


def sanitize_csv_cell(value: Any) -> str:
    """Neutralize spreadsheet formula injection when exporting CSV files."""
    if value is None:
        return ""
    text = str(value)
    if text and text[0] in ("=", "+", "-", "@", "\t", "\r"):
        return f"'{text}"
    return text
