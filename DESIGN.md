# CampusFlow Backend — Architecture, Code & Design Reference

## 1. Problem & Goals

Student chapters and clubs at VIT Vellore currently coordinate events across WhatsApp groups, Google Forms, and spreadsheets. CampusFlow replaces that workflow with a structured backend organized around **three main tabs** (`Events`, `Publish`, `Profile`):

1. **Students (e.g., Harshil)** — sign up with `@vitstudent.ac.in` (name auto-extracted from email), select interest sub-tabs on first sign-in, browse upcoming events via `For You` (most registered first) and the five sub-tabs (`Workshop`, `Hackathon`, `Technical`, `Finance`, `Others`), search by keywords or predefined tags, open expanded event detail windows, save favorites, register with FIFO waitlist protection, and review/configure their Profile including past participated events.
2. **Organizers (e.g., Aiden)** — sign up with `@vitstudent.ac.in`, receive **external verification** before unlocking the `Publish` tab, create rich workshop drafts (title, short + optional long description, date/time, predefined tags, separate links section, top cover image, contact details), publish when ready, and manage participants/check-ins/CSV exports without spreadsheets.

Non-goals for this MVP: payment processing, push notification workers, real-time chat, and university Google Workspace OAuth SSO (clean extension points are documented in Section 10).

---

## 2. System Architecture

The backend follows a layered FastAPI architecture separating HTTP routing, validation schemas, business logic services, and SQLAlchemy ORM persistence:

```mermaid
flowchart TD
    Client["Web / Mobile Clients"] --> API["FastAPI App (app/main.py)"]
    ExtAdmin["External Verification Portal / Admin Script"] -->|"X-Admin-API-Key"| API

    API --> Deps["Auth & RBAC Dependencies (app/api/deps.py)"]
    API --> Routers["Versioned API Routers (app/api/v1/*)"]
    Routers --> Schemas["Pydantic v2 Schemas (app/schemas/*)"]
    Routers --> Services["Domain Services (app/services/*)"]
    Routers --> Constants["Navigation & Tag Catalog (app/core/constants.py)"]
    Services --> Models["SQLAlchemy 2.0 Models (app/models/*)"]
    Services --> Uploads["Cover Image Storage (/uploads)"]
    Models --> DB["SQLite (dev) / PostgreSQL (prod)"]
```

### Repository Structure

```text
campusflow/
├── alembic/                 # Database migration scripts (SQLite batch mode enabled)
│   ├── env.py
│   ├── script.py.mako
│   └── versions/
├── app/
│   ├── api/
│   │   ├── deps.py          # Bearer JWT auth, optional user, verified organizer, admin/API key guards
│   │   └── v1/
│   │       ├── router.py    # Mounts all v1 routers
│   │       ├── navigation.py# Main tabs (Events, Publish, Profile), sub-tabs, predefined tags
│   │       ├── auth.py      # Register (auto name extraction), login, user profile serializer
│   │       ├── profile.py   # Unified Profile tab read/update (all 6 requested fields)
│   │       ├── users.py     # User account, interests, saved events, registrations, past events
│   │       ├── admin.py     # External organizer verification queue & allowlist
│   │       ├── categories.py# 5 sub-tab categories & predefined tag catalog
│   │       ├── events.py    # For You feed, filtered discovery, CRUD, cover upload, links, lifecycle, save
│   │       ├── organizer.py # Organizer event list & analytics summary
│   │       └── registrations.py # Register, cancel + waitlist promo, check-in, participants, CSV export
│   ├── core/
│   │   ├── config.py        # pydantic-settings .env configuration
│   │   ├── constants.py     # Main tabs, 5 sub-tabs, predefined tags, tag validator/label formatter
│   │   ├── security.py      # VIT domain check, email->name extraction, bcrypt, PyJWT, ticket codes, CSV sanitizer
│   │   └── time_utils.py    # UTC normalization & IST bold-ready event_time_display formatting
│   ├── db/
│   │   ├── base.py          # SQLAlchemy DeclarativeBase
│   │   ├── session.py       # Engine, SessionLocal, get_db, SQLite foreign keys pragma
│   │   └── seed.py          # Idempotent seed + legacy category migration helper
│   ├── models/
│   │   ├── category.py      # Category
│   │   ├── user.py          # User (with branch, year_of_study), UserInterest, ApprovedOrganizer
│   │   ├── event.py         # Event, EventLink, EventStatus
│   │   └── engagement.py    # SavedEvent, Registration, RegistrationStatus
│   ├── schemas/             # Pydantic v2 request/response contracts
│   ├── services/
│   │   ├── events.py        # Batched card serialization, detail window serializer, past events query, tag/q filtering
│   │   ├── registrations.py # Atomic seat check, FIFO waitlist promotion, check-in, safe CSV generation
│   │   └── uploads.py       # MIME + size + magic-byte validation, UUID storage, stale file cleanup
│   └── main.py              # FastAPI app factory, CORS, /uploads static mount, /health
├── tests/                   # 16 isolated pytest end-to-end API tests
├── uploads/                 # Runtime local storage for cover banners
├── alembic.ini
├── pyproject.toml
├── requirements.txt
└── requirements-dev.txt
```

---

## 3. Database Design

```mermaid
erDiagram
    USERS ||--o{ USER_INTERESTS : selects
    CATEGORIES ||--o{ USER_INTERESTS : matches
    USERS ||--o{ EVENTS : organizes
    CATEGORIES ||--o{ EVENTS : classifies
    EVENTS ||--o{ EVENT_LINKS : has
    USERS ||--o{ SAVED_EVENTS : saves
    EVENTS ||--o{ SAVED_EVENTS : saved_by
    USERS ||--o{ REGISTRATIONS : submits
    EVENTS ||--o{ REGISTRATIONS : receives

    USERS {
        int id PK
        string email UK
        string password_hash "nullable for Google-only"
        string auth_provider "local | google | both"
        string google_sub UK "nullable"
        string avatar_url "nullable"
        string full_name
        string branch
        int year_of_study
        string reg_number
        string phone
        string role
        string organization_name
        string organizer_verification_status
        text organizer_proof_note
        datetime organizer_verified_at
        string organizer_verified_by
        text organizer_rejection_reason
        bool is_active
        datetime created_at
        datetime updated_at
    }

    APPROVED_ORGANIZERS {
        int id PK
        string email UK
        string organization_name
        text notes
        string added_by
        datetime created_at
    }

    CATEGORIES {
        int id PK
        string slug UK
        string name
        text description
        int display_order
        datetime created_at
    }

    USER_INTERESTS {
        int id PK
        int user_id FK
        int category_id FK
        datetime created_at
    }

    EVENTS {
        int id PK
        int organizer_id FK
        int category_id FK
        string title
        string short_description
        text long_description
        datetime event_start_at
        datetime event_end_at
        datetime registration_deadline
        string cover_image_url
        string venue
        string organization_name
        string contact_email
        string contact_phone
        json tags
        int capacity
        bool waitlist_enabled
        string status
        datetime published_at
        datetime cancelled_at
        text cancellation_reason
        datetime created_at
        datetime updated_at
    }

    EVENT_LINKS {
        int id PK
        int event_id FK
        string label
        string url
        int position
        datetime created_at
    }

    SAVED_EVENTS {
        int id PK
        int user_id FK
        int event_id FK
        datetime created_at
    }

    REGISTRATIONS {
        int id PK
        int event_id FK
        int user_id FK
        string status
        string ticket_code UK
        string note
        datetime registered_at
        datetime promoted_from_waitlist_at
        datetime checked_in_at
        datetime cancelled_at
        datetime updated_at
    }
```

### Constraints & Indexes
- `users.email` unique + indexed; `users.organizer_verification_status` indexed for admin queues.
- `users` check constraint: `year_of_study IS NULL OR (year_of_study >= 1 AND year_of_study <= 5)`.
- `user_interests` unique constraint on `(user_id, category_id)`.
- `events` check constraints: `length(short_description) <= 200`, `capacity IS NULL OR capacity > 0`.
- `events` composite indexes: `(status, event_start_at)` and `(category_id, status)`.
- `saved_events` unique constraint on `(user_id, event_id)` (idempotent bookmarks).
- `registrations` unique constraint on `(event_id, user_id)` (re-registration after cancellation cleanly reactivates the existing row without constraint collisions).
- `registrations` composite index `(event_id, status, registered_at)` for fast counts and FIFO waitlist promotion.
- `registrations.ticket_code` unique + indexed for venue check-in lookup.
- SQLite `PRAGMA foreign_keys=ON` enabled on every connection.

---

## 4. Navigation Tabs, Sub-Tabs & Predefined Tags

`GET /api/v1/navigation` returns the exact navigation schema, dynamically locking/unlocking tabs based on authentication and organizer verification state:

- **Main Tabs**:
  1. `events` (**Events**) — Always enabled.
  2. `publish` (**Publish**) — Enabled only for externally verified organizers or admins.
  3. `profile` (**Profile**) — Enabled for authenticated users.

- **Event Sub-Tabs** (under `Events`):
  - `for-you` (**For You**) — Personalized upcoming feed ranked by `registration_count DESC`, then `event_start_at ASC`.
  - `workshop` (**Workshop**) — Suggested tags: `python`, `web-dev`, `ui-ux`, `ai-ml`, `cloud`, `robotics`, `hardware`, `git`, `beginners`.
  - `hackathon` (**Hackathon**) — Suggested tags: `team-event`, `overnight`, `web3`, `ai-ml`, `fintech`, `hardware`, `open-innovation`, `prizes`.
  - `technical` (**Technical**) — Suggested tags: `coding`, `systems`, `cybersecurity`, `ai-ml`, `data-science`, `competitive-programming`, `cloud`, `open-source`.
  - `finance` (**Finance**) — Suggested tags: `investing`, `trading`, `fintech`, `startups`, `economics`, `personal-finance`, `quant`, `case-study`.
  - `others` (**Others**) — Suggested tags: `networking`, `orientation`, `career`, `debate`, `design`, `community`, `cultural`, `sports`.

Event creation/updates validate tags strictly against this predefined catalog (via `app/core/constants.py`). Both `?tag=<slug>` / `?tags=a,b` and free-text keyword search `?q=<term>` match event tags.

---

## 5. Core Workflows

### 5.1 External Organizer Verification

```mermaid
stateDiagram-v2
    [*] --> not_requested: Student signup
    [*] --> approved: Organizer signup & email in external allowlist
    [*] --> pending: Organizer signup (not allowlisted)
    not_requested --> pending: POST /users/me/request-organizer
    not_requested --> approved: Request & email in allowlist
    pending --> approved: Admin / Allowlist approval
    pending --> rejected: Admin rejection
```

### 5.2 Expanded Event Detail Window (`GET /api/v1/events/{event_id}`)
Designed to populate the big detail modal/window in a single round-trip:
- Header & media: `cover_image_url`, `title`, `organization_name`, `category`
- Descriptions: `short_description` + full optional `long_description`
- Schedule & location: `event_start_at`, `event_end_at`, IST-formatted `event_time_display`, `registration_deadline`, `venue`
- Metadata: `tags`, labeled `tag_options`, separate `links` list, `contact_email`, `contact_phone`, `organizer`
- Attendance & user state: `registration_count`, `waitlist_count`, `checked_in_count`, `saved_count`, `capacity`, `spots_remaining`, `is_full`, `is_saved`, `is_registered`, `my_registration_status`, `my_ticket_code`, `my_waitlist_position`, `can_register`, `can_manage`

### 5.3 Profile Tab (`GET /api/v1/profile`, `PATCH /api/v1/profile`)
1. **Name**: Automatically derived from `@vitstudent.ac.in` via `extract_name_from_vit_email()` (e.g., `harshil.patel2026@vitstudent.ac.in` → `"Harshil Patel"`) if omitted on signup; editable later. `extracted_name_from_email` is always returned.
2. **Email**: Read-only login identity.
3. **Branch**: Configurable string (e.g., `CSE`, `CSE (AI & ML)`, `ECE`, `MECH`).
4. **Year of Study**: Configurable integer `1`–`5`.
5. **Interests**: Sub-tab category slugs selected at first login/signup and editable inline or via `PUT /api/v1/users/me/interests`.
6. **Past Events**: List of completed/ended events the user held `registered` or `checked_in` status for, with `attended`, `ticket_code`, `checked_in_at`, and IST `event_time_display`.

### 5.4 Registration, Capacity, Waitlist & Check-in
- Capacity checks execute inside a DB transaction; on PostgreSQL, `_lock_event_row()` applies `SELECT ... FOR UPDATE`.
- When full: if `waitlist_enabled=true`, assigns `waitlisted` status with FIFO `waitlist_position`; else returns `409 Conflict`.
- On cancellation (or organizer removal) of a confirmed seat, the earliest `waitlisted` participant (`registered_at ASC, id ASC`) is automatically promoted inside the same transaction.
- CSV exports neutralize formula injection by prefixing values starting with `=`, `+`, `-`, `@`, `\t`, or `\r` with `'`.

---

## 6. Complete API Reference (`/api/v1`)

| Method & Path | Auth | Purpose |
|---|---|---|
| `GET /health` | Public | Service & database health check |
| `GET /api/v1/navigation` | Optional User | Returns 3 main tabs (`Events`, `Publish`, `Profile`), sub-tabs, and predefined tags |
| `POST /api/v1/auth/register` | Public | Signup (`@vitstudent.ac.in`), optional `full_name` (auto-extracted), `branch`, `year_of_study`, `interest_categories`, optional organizer request |
| `POST /api/v1/auth/login` | Public | Authenticate & issue Bearer JWT |
| `GET /api/v1/auth/google/config` | Public | Returns Google Sign-In enabled flag, client ID, and `hd=vitstudent.ac.in` |
| `POST /api/v1/auth/google` | Public | Verify Google ID token (`@vitstudent.ac.in` + `hd` claim), link/create user, issue JWT |
| `GET /api/v1/auth/google/login` | Public | Generate CSRF-protected Google OAuth 2.0 consent URL (`hd=vitstudent.ac.in`) |
| `GET /api/v1/auth/google/callback` | Public | Verify OAuth `state`, exchange code for ID token, enforce `@vitstudent.ac.in`, issue JWT |
| `GET /api/v1/profile` | User | Unified Profile tab payload (all 6 fields + stats) |
| `PATCH /api/v1/profile` | User | Update name, branch, year of study, phone, reg number, org name, and interests |
| `GET /api/v1/users/me` | User | Account profile summary |
| `PATCH /api/v1/users/me` | User | Update account profile fields |
| `PUT /api/v1/users/me/interests` | User | Replace `For You` interest sub-tabs |
| `POST /api/v1/users/me/request-organizer` | User | Request external organizer verification |
| `GET /api/v1/users/me/saved-events` | User | Saved/bookmarked events |
| `GET /api/v1/users/me/registrations` | User | User registrations with ticket codes & waitlist position |
| `GET /api/v1/users/me/past-events` | User | Record of past/completed events participated in |
| `GET /api/v1/categories` | Public | List 5 sub-tab categories with counts & `suggested_tags` |
| `GET /api/v1/tags` | Public | List predefined tags (filterable by `?category=`) |
| `GET /api/v1/events/for-you` | User | Personalized feed ordered by most registered first |
| `GET /api/v1/events` | Optional User | Filter by `category`, `tag`/`tags`, keyword `q`, date range, availability, sort |
| `POST /api/v1/events` | Verified Org | Create draft (or publish immediately if valid) |
| `GET /api/v1/events/{event_id}` | Optional User | Full expanded detail window payload |
| `PATCH /api/v1/events/{event_id}` | Owner Org | Update event fields / replace links |
| `POST /api/v1/events/{event_id}/cover` | Owner Org | Upload validated cover image (JPEG/PNG/WebP) |
| `POST /api/v1/events/{event_id}/links` | Owner Org | Add a link to the event links section |
| `DELETE /api/v1/events/{event_id}/links/{link_id}` | Owner Org | Remove a link |
| `POST /api/v1/events/{event_id}/publish` | Owner Org | Publish draft (requires contact info) |
| `POST /api/v1/events/{event_id}/cancel` | Owner Org | Cancel event with optional reason |
| `POST /api/v1/events/{event_id}/complete` | Owner Org | Mark event completed |
| `DELETE /api/v1/events/{event_id}` | Owner Org | Delete draft event (admins may delete any) |
| `POST /api/v1/events/{event_id}/save` | User | Idempotently bookmark an event |
| `DELETE /api/v1/events/{event_id}/save` | User | Remove bookmark |
| `POST /api/v1/events/{event_id}/register` | User | Register or join FIFO waitlist |
| `DELETE /api/v1/events/{event_id}/register` | User | Cancel registration (auto-promotes waitlist) |
| `GET /api/v1/events/{event_id}/registrations` | Owner Org | Search/filter participants + summary counts |
| `GET /api/v1/events/{event_id}/registrations/export` | Owner Org | Download formula-safe CSV |
| `POST /api/v1/events/{event_id}/registrations/{reg_id}/check-in` | Owner Org | Check in attendee by registration ID |
| `POST /api/v1/events/{event_id}/check-in-by-code` | Owner Org | Check in attendee by ticket code |
| `DELETE /api/v1/events/{event_id}/registrations/{reg_id}` | Owner Org | Remove participant (auto-promotes waitlist) |
| `GET /api/v1/organizer/events` | Verified Org | Organizer's own events across all statuses |
| `GET /api/v1/organizer/summary` | Verified Org | Dashboard metrics & check-in rate |
| `GET /api/v1/admin/organizers/pending` | Admin / Key | List pending organizer requests |
| `POST /api/v1/admin/organizers/{user_id}/verify` | Admin / Key | Approve or reject an organizer |
| `GET /api/v1/admin/allowlist` | Admin / Key | List pre-approved organizer allowlist |
| `POST /api/v1/admin/allowlist` | Admin / Key | Add email to allowlist (auto-approves pending match) |
| `DELETE /api/v1/admin/allowlist/{email}` | Admin / Key | Remove email from allowlist |

---

## 7. Local Setup, Commands & Environment Variables

### Setup & Run

Option 1 — One-command local setup script:

```bash
git clone https://github.com/WDuck45/CampusFlow.git
cd CampusFlow
./scripts/setup.sh
.venv/bin/uvicorn app.main:app --reload
```

Option 2 — Manual setup:

```bash
git clone https://github.com/WDuck45/CampusFlow.git
cd CampusFlow
python3 -m venv .venv
source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
cp .env.example .env           # Update SECRET_KEY, ADMIN_API_KEY, and GOOGLE_CLIENT_ID
alembic upgrade head
python -m app.db.seed          # Optional idempotent demo data
uvicorn app.main:app --reload
```

Option 3 — Docker Compose (local containerized run):

```bash
docker compose up --build
```

- Swagger UI: `http://127.0.0.1:8000/docs`
- ReDoc: `http://127.0.0.1:8000/redoc`
- Live OpenAPI JSON: `http://127.0.0.1:8000/openapi.json`
- Static OpenAPI Snapshot: `docs/openapi.json`
- Health Check: `http://127.0.0.1:8000/health`
- Run Tests: `pytest` (24 tests covering auth, VIT domain & Google OAuth guards, external organizer verification, navigation & 5 sub-tabs, predefined tags, expanded event detail modal, Profile tab & past events, uploads, links, waitlists, check-in, CSV export, edge cases, and OpenAPI schema)

### Deployment (Render / Railway / Fly.io)

1. Push the repository to GitHub.
2. On **Render**, choose **New → Blueprint** and select this repository (`render.yaml` is pre-configured to build `Dockerfile`, run `alembic upgrade head` on boot via `scripts/start.sh`, expose `/health`, and auto-generate `SECRET_KEY` and `ADMIN_API_KEY`).
3. Provision a managed PostgreSQL database and set `DATABASE_URL` (using `postgresql+psycopg://...` or `postgresql://...` with the corresponding driver installed), plus `CORS_ORIGINS`, `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, and `GOOGLE_REDIRECT_URI` (matching your deployed URL `/api/v1/auth/google/callback`).
4. For persistent cover image uploads in production, mount a persistent disk or swap `app/services/uploads.py` to S3 / Cloudflare R2.

### Environment Variables

| Variable | Default | Description |
|---|---|---|
| `APP_NAME` | `CampusFlow API` | FastAPI OpenAPI title |
| `APP_ENV` | `development` | Environment name |
| `DEBUG` | `true` (example) | Debug flag |
| `API_V1_PREFIX` | `/api/v1` | Versioned API prefix |
| `DATABASE_URL` | `sqlite:///./campusflow.db` | SQLAlchemy DB URL (`postgresql+psycopg://...` in prod) |
| `AUTO_CREATE_TABLES` | `true` | Auto-create missing tables on startup |
| `SECRET_KEY` | *(dev placeholder)* | JWT signing secret (change in production) |
| `JWT_ALGORITHM` | `HS256` | JWT signing algorithm |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | `1440` | Token TTL in minutes |
| `ALLOWED_EMAIL_DOMAIN` | `vitstudent.ac.in` | Enforced email domain |
| `GOOGLE_CLIENT_ID` | `""` | Google OAuth 2.0 Client ID (single or comma-separated list for Web/Mobile) |
| `GOOGLE_CLIENT_SECRET` | `""` | Optional Google OAuth secret (needed only for `/auth/google/callback`) |
| `GOOGLE_REDIRECT_URI` | `http://127.0.0.1:8000/api/v1/auth/google/callback` | Redirect URI registered in Google Cloud Console |
| `ORGANIZER_ALLOWLIST_EMAILS` | `""` | Comma-separated pre-approved organizer emails |
| `ADMIN_API_KEY` | *(dev placeholder)* | Key for `X-Admin-API-Key` external verification |
| `UPLOAD_DIR` | `uploads` | Directory for uploaded cover images |
| `MAX_UPLOAD_SIZE_MB` | `5` | Max upload size |
| `DISPLAY_TIMEZONE` | `Asia/Kolkata` | Timezone for `event_time_display` |
| `CORS_ORIGINS` | `http://localhost:3000,http://localhost:5173` | Allowed frontend origins |
| `SHORT_DESCRIPTION_MAX_LENGTH` | `200` | Summary character limit |
| `SEED_ADMIN_EMAIL` | `admin@vitstudent.ac.in` | Seeded admin email |
| `SEED_ADMIN_PASSWORD` | `AdminChangeMe123!` | Seeded admin password |

### Local Dev Seed Accounts (`python -m app.db.seed`)

| Persona | Email | Password | Notes |
|---|---|---|---|
| Admin | `admin@vitstudent.ac.in` | `AdminChangeMe123!` | Admin role |
| Aiden (Organizer) | `aiden.sharma2023@vitstudent.ac.in` | `Organizer123!` | Verified (`IEEE-VIT Student Chapter`), CSE Yr 4 |
| Priya (Organizer) | `priya.nair2024@vitstudent.ac.in` | `Organizer123!` | Pending (`Robotics Club VIT`), MECH Yr 3 |
| Harshil (Student) | `harshil.patel2026@vitstudent.ac.in` | `Student123!` | Interests: `workshop`, `technical`, CSE Yr 1, 1 past attended event |

### Example API Requests

```bash
# Sign up (name automatically extracted from email as "Harshil Patel")
curl -X POST http://127.0.0.1:8000/api/v1/auth/register \
  -H "Content-Type: application/json" \
  -d '{
    "email": "new.student2026@vitstudent.ac.in",
    "password": "StrongPassword123!",
    "branch": "CSE",
    "year_of_study": 1,
    "interest_categories": ["workshop", "finance"]
  }'

# Google Sign-In with a VIT Google ID token (from Google Identity Services / mobile SDK)
curl -X POST http://127.0.0.1:8000/api/v1/auth/google \
  -H "Content-Type: application/json" \
  -d '{
    "id_token": "<GOOGLE_OIDC_ID_TOKEN>",
    "branch": "CSE",
    "year_of_study": 1,
    "interest_categories": ["workshop", "technical"]
  }'

# Google OAuth 2.0 config & redirect URL helper
curl http://127.0.0.1:8000/api/v1/auth/google/config
curl http://127.0.0.1:8000/api/v1/auth/google/login

# Fetch navigation schema (3 main tabs, 5 sub-tabs, predefined tags)
curl http://127.0.0.1:8000/api/v1/navigation

# Filter by sub-tab and predefined tag
curl "http://127.0.0.1:8000/api/v1/events?category=finance&tag=fintech"

# Fetch unified Profile tab
curl http://127.0.0.1:8000/api/v1/profile \
  -H "Authorization: Bearer <USER_JWT>"

# Update Profile tab fields
curl -X PATCH http://127.0.0.1:8000/api/v1/profile \
  -H "Authorization: Bearer <USER_JWT>" \
  -H "Content-Type: application/json" \
  -d '{"branch": "CSE (AI & ML)", "year_of_study": 2, "interest_categories": ["hackathon", "technical"]}'

# Upload cover image & publish event
curl -X POST http://127.0.0.1:8000/api/v1/events/<EVENT_ID>/cover \
  -H "Authorization: Bearer <ORGANIZER_JWT>" \
  -F "file=@poster.png"
```

---

## 8. Key Design Decisions & Security Controls

1. **Exact `@vitstudent.ac.in` domain validation** prevents external domains and subdomain spoofing (`user@vitstudent.ac.in.evil.com`).
2. **External organizer verification separated from signup** so requesting organizer access never elevates privileges on its own; admin API key checks use `secrets.compare_digest`.
3. **Curated predefined tag catalog** ensures clean filtering across sub-tabs and keyword search without arbitrary duplicate tags.
4. **Cross-dialect tag search** uses `cast(Event.tags, String).ilike(...)` so tag filtering and keyword search behave identically on SQLite and PostgreSQL.
5. **Batched event card queries** eliminate N+1 query overhead on `For You` and category feeds.
6. **Direct `bcrypt` hashing** avoids deprecated `passlib` issues on Python 3.14.
7. **Binary magic-byte image checks** reject spoofed file extensions and enforce randomized UUID filenames plus stale local file cleanup.
8. **Safe URLs & CSV export**: links accept only `http`/`https`; CSV cells neutralize spreadsheet formula injection.
9. **UTC storage, IST display**: `ensure_utc()` prevents SQLite naive/aware comparison errors while `event_time_display` renders cleanly in `Asia/Kolkata`.
10. **Soft cancellation over hard delete** preserves attendee history and waitlist consistency.

---

## 9. Assumptions

- Single-campus deployment (VIT Vellore), formatting times in `Asia/Kolkata` (`IST`).
- Real email inbox verification / Google OAuth (`hd=vitstudent.ac.in`) is deferred outside this MVP; domain format is enforced strictly at the API boundary.
- Each event belongs to one primary sub-tab (`workshop`, `hackathon`, `technical`, `finance`, or `others`) plus zero or more predefined tags.
- Free campus events (no payment processing).
- Name extraction assumes VIT-style email local parts separated by `.`, `_`, or `-` with optional trailing batch digits (e.g., `first.last2026@vitstudent.ac.in`).
- Waitlist promotion returns `promoted_user_email` / `promoted_registration_id` so an external notification worker can dispatch emails/alerts.

---

## 10. Future Production Roadmap

- PostgreSQL + PgBouncer (`SELECT ... FOR UPDATE` already wired for non-SQLite dialects).
- Google Workspace SSO (`hd=vitstudent.ac.in`) or email OTP verification.
- Object storage (S3 / Cloudflare R2) with presigned uploads and CDN delivery.
- Async notification workers for registration confirmations, waitlist promotions, and reminders.
- Rate limiting, refresh tokens, and persistent admin audit logs.
