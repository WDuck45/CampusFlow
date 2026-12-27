from pathlib import Path
from uuid import uuid4

from fastapi import HTTPException, UploadFile, status

from app.core.config import get_settings

ALLOWED_IMAGE_TYPES: dict[str, str] = {
    "image/jpeg": ".jpg",
    "image/png": ".png",
    "image/webp": ".webp",
}


def _detect_image_extension(header: bytes) -> str | None:
    """Validate real image magic bytes to prevent spoofed Content-Type uploads."""
    if header.startswith(b"\x89PNG\r\n\x1a\n"):
        return ".png"
    if header.startswith(b"\xff\xd8\xff"):
        return ".jpg"
    if len(header) >= 12 and header[:4] == b"RIFF" and header[8:12] == b"WEBP":
        return ".webp"
    return None


async def save_cover_image(upload: UploadFile) -> str:
    """Validate and persist an uploaded event cover image, returning its public URL path."""
    settings = get_settings()
    content_type = (upload.content_type or "").lower()
    if content_type not in ALLOWED_IMAGE_TYPES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Unsupported image format. Allowed types: JPEG, PNG, WebP.",
        )

    data = await upload.read(settings.max_upload_bytes + 1)
    if not data:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Uploaded file is empty.",
        )
    if len(data) > settings.max_upload_bytes:
        raise HTTPException(
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            detail=f"Image exceeds maximum size of {settings.MAX_UPLOAD_SIZE_MB} MB.",
        )

    detected_ext = _detect_image_extension(data[:16])
    if detected_ext is None or detected_ext != ALLOWED_IMAGE_TYPES[content_type]:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="File contents do not match the declared image format.",
        )

    upload_dir: Path = settings.upload_path
    upload_dir.mkdir(parents=True, exist_ok=True)

    filename = f"{uuid4().hex}{detected_ext}"
    target = upload_dir / filename
    target.write_bytes(data)
    return f"/uploads/{filename}"


def remove_local_upload(url: str | None) -> None:
    """Best-effort delete of a previously uploaded local cover image."""
    if not url or not url.startswith("/uploads/"):
        return
    filename = Path(url).name
    if not filename or filename in (".", ".."):
        return
    settings = get_settings()
    target = settings.upload_path / filename
    try:
        if target.is_file():
            target.unlink()
    except OSError:
        pass
