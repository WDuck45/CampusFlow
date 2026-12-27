# AI Use Disclosure (`AI_USE.md`)

This file documents how AI assistance was used while designing, implementing, testing, and documenting the CampusFlow backend.

## Tool Used
- **Antigravity** (Google DeepMind coding assistant)

## Where and How AI Was Used

1. **Architecture & Requirements Breakdown**
   - Translated the CampusFlow problem statement, user personas (Harshil & Aiden), and subsequent tab/profile refinements into a structured FastAPI + SQLAlchemy 2.0 + Alembic + Pydantic v2 backend.
   - Modeled the 3 main tabs (`Events`, `Publish`, `Profile`), the 5 event sub-tabs (`Workshop`, `Hackathon`, `Technical`, `Finance`, `Others`), the predefined tag taxonomy, external organizer verification workflow, event lifecycle, and personalized `For You` ranking logic.

2. **Code Scaffolding & Implementation**
   - Generated the modular project layout under `app/` (`core`, `db`, `models`, `schemas`, `services`, `api/v1`) and `alembic/`.
   - Implemented security and validation helpers: strict `@vitstudent.ac.in` domain validation, automatic name extraction from VIT email addresses, `bcrypt` password hashing, `PyJWT` token handling, constant-time admin API key verification, predefined tag validation, magic-byte cover image upload checks, URL scheme filtering, and CSV formula-injection neutralization.
   - Implemented the unified Profile tab (`branch`, `year_of_study`, `interests`, `past_events`), expanded event detail modal payloads, capacity/FIFO waitlist auto-promotion, venue check-in by ticket code, and idempotent seeding with legacy category migration.
   - Added Google Sign-In (OAuth 2.0 / OIDC ID token verification via `google-auth` + redirect/callback flow) strictly enforcing verified `@vitstudent.ac.in` Google Workspace accounts (`hd` claim, exact domain, signed CSRF `state`, safe account linking via `google_sub`, and full organizer verification preservation).

3. **Database Migrations & Automated Testing**
   - Configured Alembic with SQLite batch mode and generated/applied both schema migrations (initial schema and `users.branch` / `users.year_of_study`).
   - Wrote and executed the `pytest` suite (`tests/` — 24 tests) covering auth, domain enforcement, external organizer verification, navigation & sub-tabs, predefined tags, expanded event details, Profile tab configuration & past events, uploads, links, waitlists, check-in, CSV export, organizer summaries, authorization/edge cases, and OpenAPI schema checks.
   - Added finishing-touch artifacts: `scripts/setup.sh`, `scripts/start.sh`, `Dockerfile`, `docker-compose.yml`, `render.yaml`, enriched OpenAPI tag metadata, and exported `docs/openapi.json`.
   - Diagnosed and fixed issues caught during testing (such as `pythonpath` discovery in `pyproject.toml` and moving `get_settings()` inside `create_app()` for dynamic static-upload mounting).

4. **Documentation**
   - Structured `README.md` as a concise, code-free technical explanation.
   - Consolidated all architecture diagrams, ER diagram, folder structure, API reference, setup commands, environment variables, example requests, design decisions, and assumptions into `DESIGN.md`.
   - Maintained this `AI_USE.md`.

## Notes for Review Before Production Deployment
- Replace default placeholder secrets (`SECRET_KEY`, `ADMIN_API_KEY`, and seeded passwords) in `.env` with strong production values.
- Swap `DATABASE_URL` to PostgreSQL and replace local `/uploads` disk storage with managed object storage (e.g., S3/R2).
- Add real `@vitstudent.ac.in` inbox/SSO verification (Google OAuth `hd=vitstudent.ac.in` or email OTP) before opening public registration.
