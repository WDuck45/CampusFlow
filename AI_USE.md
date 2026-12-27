# AI Use Disclosure (`AI_USE.md`)

This file documents how AI assistance was used while designing, implementing, testing, and documenting the CampusFlow backend.

## Tool Used
- **Antigravity** (Google DeepMind coding assistant)

## Where and How AI Was Used

1. **Architecture & Requirements Breakdown**
   - Translated the CampusFlow problem statement and user personas (Harshil & Aiden) into a structured backend plan: FastAPI + SQLAlchemy 2.0 + Alembic + Pydantic v2 + SQLite (PostgreSQL-ready).
   - Modeled the external organizer verification workflow (`pending` / `approved` / `rejected` + external allowlist + `X-Admin-API-Key`), event lifecycle (`draft` / `published` / `cancelled` / `completed`), and personalized `For You` ranking logic.

2. **Code Scaffolding & Implementation**
   - Generated the modular project structure (`app/core`, `app/db`, `app/models`, `app/schemas`, `app/services`, `app/api/v1`, `alembic`).
   - Implemented security and validation helpers: strict `@vitstudent.ac.in` domain validation, `bcrypt` password hashing, `PyJWT` token handling, constant-time admin API key verification, magic-byte validation for cover image uploads, URL scheme filtering, and CSV formula-injection neutralization.
   - Implemented registration logic with capacity enforcement, duplicate guards, ticket codes (`CF-XXXXXXXX`), cancellation reactivation, and FIFO waitlist auto-promotion.
   - Created the idempotent seed script (`app/db/seed.py`) with sample categories, demo accounts, and events.

3. **Database Migrations & Automated Testing**
   - Configured Alembic (`alembic.ini`, `alembic/env.py`) with SQLite batch mode and generated/verified the initial schema migration.
   - Wrote the `pytest` test suite (`tests/`) covering auth & domain checks, external organizer verification, event validation & lifecycle, `For You` ranking & bookmarks, cover image uploads & link management, waitlist promotion, check-in, CSV export, and organizer dashboard summaries.
   - Executed tests and fixed configuration issues encountered (e.g., adding `pythonpath = ["."]` to `pyproject.toml` for clean test discovery).

4. **Documentation**
   - Drafted `README.md`, `DESIGN.md` (including Mermaid architecture, ER, and state diagrams), and this `AI_USE.md`.

## Notes for Review Before Production Deployment
- Replace default placeholder secrets (`SECRET_KEY`, `ADMIN_API_KEY`, and seeded passwords) in `.env` with strong production values.
- Swap `DATABASE_URL` to PostgreSQL and replace local `/uploads` disk storage with managed object storage (e.g., S3/R2).
- Add real `@vitstudent.ac.in` inbox/SSO verification (Google OAuth `hd=vitstudent.ac.in` or email OTP) before opening public registration.
