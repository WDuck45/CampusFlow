# CampusFlow Backend

CampusFlow is a backend platform built for **VIT Vellore** to replace scattered WhatsApp announcements, Google Forms, and participant spreadsheets with a single structured service for event discovery, workshop publishing, and attendance tracking.

It is built in Python using FastAPI, SQLAlchemy 2.0, Pydantic v2, and Alembic, backed by SQLite for zero-configuration local development and structured for direct migration to PostgreSQL in production.

## Core Experience & Main Tabs

The backend models three primary application tabs, with access control enforced by account state:

- **Events** — The public and personalized discovery hub for upcoming campus events. Includes a personalized **For You** feed (matching the interests selected at first sign-in and ranked by highest registration count first) alongside five topic sub-tabs: **Workshop**, **Hackathon**, **Technical**, **Finance**, and **Others**. Each sub-tab supports predefined topic tags, keyword search (including tag matching), date and availability filters, and sorting. Selecting any event opens an expanded detail view payload carrying the top cover image, full title, short summary, optional long description, bold-ready IST date and time string, registration deadline, venue, predefined tag metadata, separate resource links, organizer contact details, seat counts, ticket status, and action flags.
- **Publish** — Accessible only to `@vitstudent.ac.in` accounts that have been externally confirmed as organizers (through the admin verification queue or pre-approved chapter allowlist). Verified organizers can save events as drafts, upload validated cover images, attach structured links, provide a character-limited short summary and optional long description, add required contact details, publish when ready, track registrations and waitlists, check attendees in by ID or venue ticket code, and export spreadsheet-safe CSV reports.
- **Profile** — A unified configuration and history view for both students and organizers. Exposes six core sections: **Name** (automatically extracted from the user's `@vitstudent.ac.in` email when not explicitly provided), **Email** (locked to the authenticated login address), **Branch**, **Year of Study**, **Interests** (initially selected at sign-up and editable at any time to immediately reshape the For You feed), and **Past Events** (a record of ended or completed events the user registered for or checked into).

## Key Technical Capabilities

- **Institutional Identity Gate**: Only exact `@vitstudent.ac.in` email addresses are permitted for registration and sign-in, preventing external domains and subdomain spoofing. CampusFlow also includes full **Google Sign-In (OAuth 2.0 / OIDC)** restricted to verified `@vitstudent.ac.in` Google Workspace accounts through both Google ID token verification and redirect-based OAuth callback flows, checking signature, audience, verified email status, and the Google hosted-domain claim while preserving account linking and organizer verification rules.
- **External Organizer Verification**: Requesting organizer status never grants publishing rights automatically. Approval must come from an authenticated administrator or an external verification service presenting a valid admin API key, or via a pre-approved allowlist.
- **Predefined Tag Taxonomy**: Tags are curated per sub-tab and validated server-side so event creation and keyword discovery remain consistent and free of duplicate or malformed labels.
- **Capacity, Waitlist & Check-In Integrity**: Registrations enforce deadlines, duplicate guards, and seat capacities. Full events with waitlists enabled place students into a FIFO queue and automatically promote the next waiting student whenever a confirmed participant cancels. Each registration carries a unique venue ticket code.
- **Media & Export Safety**: Uploaded cover images are validated by MIME type, size limit, and real binary magic bytes before storage under randomized filenames. Exported CSV files neutralize formula injection characters so spreadsheets open safely.
- **Bookmarking & Organizer Analytics**: Students can idempotently save and unsave events; verified organizers receive live counts across drafts, published events, active seats, waitlists, saves, and check-in rates.

## Technology Stack

- **Runtime & Web Framework**: Python with FastAPI and Uvicorn, providing typed request validation and auto-generated OpenAPI documentation.
- **Data Layer & Migrations**: SQLAlchemy 2.0 ORM with Alembic migrations, foreign key enforcement, composite indexes, and check constraints.
- **Security**: Google OAuth 2.0 / OIDC ID token verification (`google-auth`) restricted by hosted domain, salted bcrypt password hashing, signed JWT Bearer tokens, CSRF-protected OAuth state tokens, constant-time admin API key comparison, URL scheme validation, and binary file-signature checks.
- **Testing**: Automated pytest suite running against isolated temporary databases and upload directories.

## Running & Documentation

A one-command setup script (`scripts/setup.sh`) provisions the virtual environment, installs dependencies, initializes the environment configuration file, applies all Alembic database migrations, and seeds demo data. Interactive Swagger documentation is served automatically at `/docs`, ReDoc at `/redoc`, and a static OpenAPI 3.1 schema snapshot is committed at `docs/openapi.json` for direct inspection or import into API clients.

Containerized deployment configuration (`Dockerfile`, `docker-compose.yml`, `render.yaml`, and a migration-first production startup script) is included so the API can be deployed directly to Render, Railway, Fly.io, or any Docker host. Note that this submission is not currently live-hosted from this environment; full local setup commands, deployment steps, architecture diagrams, database schema, complete endpoint reference, environment variables, example requests, security decisions, and assumptions are documented in [DESIGN.md](DESIGN.md). AI assistance disclosure is recorded in [AI_USE.md](AI_USE.md).
