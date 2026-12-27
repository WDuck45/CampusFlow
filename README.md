# CampusFlow Backend

A Python **FastAPI** backend for **CampusFlow** — a campus event discovery, publishing, and participant management platform built for **VIT Vellore**. It replaces scattered WhatsApp posters, Google Forms, and spreadsheets with one structured API for students and verified student chapter organizers.

---

## Key Features

### For Students (e.g., Harshil)
- **Strict VIT Domain Accounts**: Signup/login restricted to `@vitstudent.ac.in` addresses (case-normalized, exact domain check).
- **Onboarding Interest Selection**: Students choose topic categories at account creation (editable anytime).
- **Personalized "For You" Feed**: Displays upcoming published events matching the student's selected categories, **ranked by most registered events first** (with soonest event start as tie-breaker), returning card-ready fields (`cover_image_url`, `title`, `short_description`, `event_start_at`, and IST-formatted `event_time_display` ready to render in bold).
- **Topic Tabs & Search**: Browse across `Technical`, `Workshop`, `Hackathon`, `Seminar`, `Cultural`, `Sports`, and `Other`, plus keyword search, date filters, availability filter, and sorting (`popular`, `soonest`, `newest`).
- **Save / Bookmark Events**: Idempotently save and unsave workshops to view later.
- **One-Click Registration & Waitlist**: Unique `CF-XXXXXXXX` ticket code per registration, duplicate guard, registration deadline enforcement, automatic waitlist placement when full, and FIFO auto-promotion when someone cancels.

### For Organizers (e.g., Aiden)
- **External Organizer Verification**: Signing up as an organizer does **not** grant hosting privileges automatically. Accounts must be externally confirmed via the admin verification API or pre-approved allowlist before creating or publishing events.
- **Structured Workshop Creation**:
  1. Title (`title`)
  2. Two-part description: character-limited `short_description` (max 200 chars) + optional `long_description`
  3. Event start/end date & time (UTC stored, IST display string generated) + optional registration deadline
  4. Separate links section (`event_links` table with validated `http`/`https` URLs & labels)
  5. Top cover picture (URL or validated multipart image upload: JPEG, PNG, WebP with magic-byte verification)
  6. Contact details (`contact_email` and/or `contact_phone`, at least one required to publish)
  - Plus venue, tags, capacity, and waitlist toggle.
- **Draft → Publish Lifecycle**: Save incomplete events as drafts, upload cover posters, add links, and publish only when ready.
- **Participant Management (No Spreadsheets)**: Searchable/filterable attendee lists, status summary counts, attendance check-in (by ID or venue ticket code), waitlist management, dashboard summary metrics, and formula-injection-safe **CSV export**.

---

## Tech Stack

| Layer | Technology | Why |
|---|---|---|
| Language | **Python 3.11+** (tested on 3.14) | Clean typing, strong ecosystem, rapid iteration |
| Web Framework | **FastAPI** + **Uvicorn** | Automatic OpenAPI/Swagger UI, dependency injection, Pydantic validation |
| ORM & Database | **SQLAlchemy 2.0** + **SQLite** (PostgreSQL-ready) | Zero-config local development; portable relational schema |
| Migrations | **Alembic** | Version-controlled schema changes with batch mode for SQLite |
| Validation & Config | **Pydantic v2** + **pydantic-settings** | Strict input validation and `.env` configuration |
| Auth & Security | **PyJWT** + **bcrypt** | Stateless Bearer JWTs and modern salted password hashing |
| File Uploads | **python-multipart** + local static mount | Validated cover image uploads served at `/uploads/...` |
| Testing | **pytest** + **httpx** | Fast, isolated end-to-end API tests |

---

## Project Structure

```text
campusflow/
├── alembic/                 # Database migrations
├── app/
│   ├── api/
│   │   ├── deps.py          # Auth, RBAC, and external admin API key guards
│   │   └── v1/              # Modular routers (auth, users, admin, categories, events, organizer, registrations)
│   ├── core/                # Config, security helpers, UTC/IST time utilities
│   ├── db/                  # SQLAlchemy Base, session setup, idempotent seed script
│   ├── models/              # ORM models (User, Category, Event, EventLink, SavedEvent, Registration)
│   ├── schemas/             # Pydantic request/response contracts
│   ├── services/            # Event queries/formatting, uploads, registration/waitlist/CSV logic
│   └── main.py              # FastAPI app factory, CORS, /uploads static mount, /health
├── tests/                   # Automated API test suite
├── uploads/                 # Runtime directory for uploaded event cover images
├── alembic.ini
├── pyproject.toml
├── requirements.txt
├── requirements-dev.txt
├── .env.example
├── DESIGN.md
├── AI_USE.md
└── README.md
```

---

## Setup Instructions

### 1. Clone and create a virtual environment

```bash
git clone <your-repo-url>
cd campusflow
python3 -m venv .venv
source .venv/bin/activate      # On Windows: .venv\Scripts\activate
```

### 2. Install dependencies

```bash
pip install -r requirements-dev.txt
```

### 3. Configure environment variables

```bash
cp .env.example .env
```

Edit `.env` to set your own `SECRET_KEY` and `ADMIN_API_KEY` before deploying anywhere shared.

### 4. Apply database migrations

```bash
alembic upgrade head
```

### 5. Seed sample categories & demo accounts (optional, idempotent)

```bash
python -m app.db.seed
```

This seeds the core tabs (`Technical`, `Workshop`, `Hackathon`, `Seminar`, `Cultural`, `Sports`, `Other`), sample published workshops/events with varied registration counts, and these **local dev-only** accounts:

| Persona | Email | Password | Status |
|---|---|---|---|
| Admin | `admin@vitstudent.ac.in` | `AdminChangeMe123!` | Admin (configurable via `.env`) |
| Aiden (Organizer) | `aiden.sharma2023@vitstudent.ac.in` | `Organizer123!` | Externally verified (`IEEE-VIT Student Chapter`) |
| Priya (Organizer) | `priya.nair2024@vitstudent.ac.in` | `Organizer123!` | Pending verification (`Robotics Club VIT`) |
| Harshil (Student) | `harshil.patel2026@vitstudent.ac.in` | `Student123!` | Interests: `workshop`, `technical` |

### 6. Start the API server

```bash
uvicorn app.main:app --reload
```

- Interactive Swagger Docs: `http://127.0.0.1:8000/docs`
- ReDoc: `http://127.0.0.1:8000/redoc`
- Health Check: `http://127.0.0.1:8000/health`

### 7. Run automated tests

```bash
pytest
```

---

## Environment Variables

| Variable | Default | Description |
|---|---|---|
| `APP_NAME` | `CampusFlow API` | FastAPI OpenAPI title |
| `APP_ENV` | `development` | Environment name (`development`, `staging`, `production`) |
| `DEBUG` | `true` (example) | Debug flag |
| `API_V1_PREFIX` | `/api/v1` | Base prefix for versioned API routes |
| `DATABASE_URL` | `sqlite:///./campusflow.db` | SQLAlchemy DB URL (swap for `postgresql+psycopg://...` in production) |
| `AUTO_CREATE_TABLES` | `true` | Auto-create missing tables on startup (set `false` when using Alembic strictly) |
| `SECRET_KEY` | *(dev placeholder)* | Signing secret for JWT access tokens — **must be changed in production** |
| `JWT_ALGORITHM` | `HS256` | JWT signing algorithm |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | `1440` | Access token lifetime in minutes |
| `ALLOWED_EMAIL_DOMAIN` | `vitstudent.ac.in` | Required email domain for signup/login |
| `ORGANIZER_ALLOWLIST_EMAILS` | `""` | Comma-separated pre-approved `@vitstudent.ac.in` organizer emails |
| `ADMIN_API_KEY` | *(dev placeholder)* | Key accepted via `X-Admin-API-Key` for external organizer verification |
| `UPLOAD_DIR` | `uploads` | Directory for uploaded event cover images |
| `MAX_UPLOAD_SIZE_MB` | `5` | Maximum allowed cover image upload size |
| `DISPLAY_TIMEZONE` | `Asia/Kolkata` | Timezone used for `event_time_display` strings |
| `CORS_ORIGINS` | `http://localhost:3000,http://localhost:5173` | Comma-separated allowed frontend origins |
| `SHORT_DESCRIPTION_MAX_LENGTH` | `200` | Documented card summary length limit |
| `SEED_ADMIN_EMAIL` | `admin@vitstudent.ac.in` | Email used by `python -m app.db.seed` |
| `SEED_ADMIN_PASSWORD` | `AdminChangeMe123!` | Password used by `python -m app.db.seed` |

---

## Quick API Walkthrough

### Sign up as a student with interests
```bash
curl -X POST http://127.0.0.1:8000/api/v1/auth/register \
  -H "Content-Type: application/json" \
  -d '{
    "email": "new.student2026@vitstudent.ac.in",
    "password": "StrongPassword123!",
    "full_name": "Harshil Patel",
    "reg_number": "26BCE0119",
    "interest_categories": ["workshop", "technical"]
  }'
```

### Externally verify a pending organizer (Admin / External Service)
```bash
curl -X POST http://127.0.0.1:8000/api/v1/admin/organizers/<USER_ID>/verify \
  -H "X-Admin-API-Key: change-this-admin-api-key-in-production" \
  -H "Content-Type: application/json" \
  -d '{"decision": "approved"}'
```

### Create a workshop draft & upload cover banner (Verified Organizer)
```bash
curl -X POST http://127.0.0.1:8000/api/v1/events \
  -H "Authorization: Bearer <ORGANIZER_JWT>" \
  -H "Content-Type: application/json" \
  -d '{
    "title": "Build REST APIs with FastAPI",
    "short_description": "Hands-on backend workshop covering Python, SQLAlchemy, auth, and testing.",
    "long_description": "Bring your laptop. We will ship a tested API together.",
    "category_slug": "workshop",
    "event_start_at": "2027-01-10T05:00:00Z",
    "event_end_at": "2027-01-10T08:00:00Z",
    "links": [{"label": "Starter Repo", "url": "https://github.com/ieee-vit/fastapi-workshop"}],
    "contact_email": "events@ieeevit.org",
    "contact_phone": "+91-9876543210",
    "venue": "SJT 423",
    "capacity": 60,
    "publish_now": false
  }'

curl -X POST http://127.0.0.1:8000/api/v1/events/<EVENT_ID>/cover \
  -H "Authorization: Bearer <ORGANIZER_JWT>" \
  -F "file=@poster.png"
```

### Discover events ("For You" & topic tabs)
```bash
# Personalized feed ranked by most registered events first
curl http://127.0.0.1:8000/api/v1/events/for-you \
  -H "Authorization: Bearer <STUDENT_JWT>"

# Topic tab browsing
curl "http://127.0.0.1:8000/api/v1/events?category=workshop&sort=popular"
```

### Register, check in, and export CSV
```bash
# Student registers
curl -X POST http://127.0.0.1:8000/api/v1/events/<EVENT_ID>/register \
  -H "Authorization: Bearer <STUDENT_JWT>"

# Organizer checks in at venue using ticket code
curl -X POST http://127.0.0.1:8000/api/v1/events/<EVENT_ID>/check-in-by-code \
  -H "Authorization: Bearer <ORGANIZER_JWT>" \
  -H "Content-Type: application/json" \
  -d '{"ticket_code": "CF-8A2F91C3"}'

# Organizer exports spreadsheet-safe CSV
curl http://127.0.0.1:8000/api/v1/events/<EVENT_ID>/registrations/export \
  -H "Authorization: Bearer <ORGANIZER_JWT>" -o participants.csv
```

See [DESIGN.md](DESIGN.md) for architecture, database schema, API reference, key decisions, and assumptions, and [AI_USE.md](AI_USE.md) for AI usage transparency.
