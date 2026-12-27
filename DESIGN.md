# CampusFlow Backend — Design Document

## 1. Problem & Goals

Student chapters and clubs at VIT Vellore currently coordinate events across WhatsApp groups, Google Forms, and spreadsheets. CampusFlow unifies this into a single backend serving two primary personas:

1. **Students (e.g., Harshil)** — sign up with `@vitstudent.ac.in`, choose preferred topic categories during onboarding, discover upcoming events ranked by popularity (`For You` and category tabs), save events for later, and register in one click.
2. **Organizers (e.g., Aiden)** — sign up with `@vitstudent.ac.in`, get **externally verified** before hosting, create rich workshop drafts (title, short + optional long description, date/time, separate links section, top cover image, contact details), publish when ready, and manage participants/attendance without spreadsheets.

Non-goals for this MVP: payment processing, native mobile push infrastructure, real-time WebSocket chat, and full university SSO integration (though extension points are cleanly designed).

---

## 2. Architecture

The backend follows a clean layered FastAPI architecture separating HTTP concerns, validation contracts, business logic, and persistence:

```mermaid
flowchart TD
    Client["Web / Mobile Clients"] --> API["FastAPI App (app/main.py)"]
    ExtAdmin["External Verification Portal / Admin Script"] -->|"X-Admin-API-Key"| API

    API --> Deps["Auth & RBAC Dependencies (app/api/deps.py)"]
    API --> Routers["Versioned API Routers (app/api/v1/*)"]
    Routers --> Schemas["Pydantic v2 Schemas (app/schemas/*)"]
    Routers --> Services["Domain Services (app/services/*)"]
    Services --> Models["SQLAlchemy 2.0 Models (app/models/*)"]
    Services --> Uploads["Cover Image Storage (/uploads)"]
    Models --> DB["SQLite (dev) / PostgreSQL (prod)"]
```

- **Routers** (`app/api/v1/`): Thin HTTP adapters for `auth`, `users`, `admin`, `categories`, `events`, `organizer`, and `registrations`.
- **Schemas** (`app/schemas/`): Strict input/output contracts enforcing domain email rules, description length caps, URL scheme safety, and consistent card/detail payloads.
- **Services** (`app/services/`): Encapsulates non-trivial logic (batched event card serialization without N+1 queries, registration/waitlist FIFO promotion, magic-byte image validation, formula-safe CSV export).
- **Models** (`app/models/`): Declarative SQLAlchemy 2.0 schema with explicit foreign keys, check constraints, unique constraints, and composite indexes.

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
        string password_hash
        string full_name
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

### Notable Constraints & Indexes
- `users.email` unique + indexed; `users.organizer_verification_status` indexed for admin queues.
- `user_interests` unique constraint on `(user_id, category_id)`.
- `events` check constraints: `length(short_description) <= 200`, `capacity IS NULL OR capacity > 0`.
- `events` composite indexes: `(status, event_start_at)` and `(category_id, status)` for fast feed and tab filtering.
- `saved_events` unique constraint on `(user_id, event_id)` guaranteeing idempotent bookmarks.
- `registrations` unique constraint on `(event_id, user_id)` preventing duplicate rows per user/event; reactivating a cancelled row keeps history clean and avoids duplicate constraint errors.
- `registrations` composite index `(event_id, status, registered_at)` for fast counts and FIFO waitlist promotion.
- `registrations.ticket_code` unique + indexed for fast venue check-in lookup.
- SQLite `PRAGMA foreign_keys=ON` enabled on every connection.

---

## 4. Core Workflows

### 4.1 External Organizer Verification

Users register with `@vitstudent.ac.in`. Requesting `role="organizer"` **never** grants hosting permission by itself:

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

- External verification can happen in two ways:
  1. **Pre-approved allowlist** (`approved_organizers` DB table or `ORGANIZER_ALLOWLIST_EMAILS` env var), representing verified Student Welfare / chapter lead lists.
  2. **Admin Verification API** (`/api/v1/admin/organizers/{user_id}/verify`), accessible either by an `admin` role JWT or an external system presenting `X-Admin-API-Key` (compared with `secrets.compare_digest`).

### 4.2 Event Lifecycle & Workshop Creation

- `draft` → `published` → `completed`
- `draft` or `published` → `cancelled`
- Publishing requires at least one contact detail (`contact_email` or `contact_phone`).
- Draft events are visible only to the owning organizer (or an admin) and cannot be saved or registered for.
- Published events cannot be hard-deleted by organizers — they are cancelled to preserve participant records and auditability.
- Separate `event_links` table allows structured, labeled resources (`Starter Repo`, `Discord`, `Slides`, `Website`) manageable individually or via bulk update.

### 4.3 "For You" Recommendation & Discovery Representation

- `GET /api/v1/events/for-you` filters upcoming `published` events matching the authenticated student's selected `interest_categories` and orders by:
  1. `registration_count DESC` (count of `registered` + `checked_in` seats) — **most registered events first**
  2. `event_start_at ASC` as deterministic tie-breaker
- If a user has no interests selected or zero matching upcoming events, `fallback_to_popular=true` (default) falls back to popular campus events and sets `fallback_used: true` with an explanatory `message` so the frontend can display a clear banner.
- Every discovery card returns:
  - `cover_image_url` (banner image at the top)
  - `title` (head title)
  - `short_description` (bounded base description)
  - `event_start_at`, `event_end_at`, and `event_time_display` (e.g., `"Sat, 02 Jan 2027 · 10:00 AM – 1:00 PM IST"`, ready to display in **bold**)
  - `category`, `venue`, `organization_name`, `registration_count`, `spots_remaining`, `is_full`, `is_saved`, `is_registered`, `my_registration_status`
- Topic tabs (`GET /api/v1/events?category=<slug>`) support `technical`, `workshop`, `hackathon`, `seminar`, `cultural`, `sports`, and `other`.

### 4.4 Registrations, Capacity, Waitlist & Check-in

- Capacity checks run inside a transaction; on databases supporting row-level locks (PostgreSQL), `_lock_event_row` executes `SELECT ... FOR UPDATE` on the event row to prevent oversubscription races.
- When `active_count >= capacity`:
  - If `waitlist_enabled=true`, the user is added as `waitlisted` with a computed FIFO `waitlist_position`.
  - Otherwise, returns `409 Conflict`.
- When a confirmed participant cancels (or is removed by the organizer), the earliest `waitlisted` user (`registered_at ASC, id ASC`) is automatically promoted to `registered` in the same transaction, recording `promoted_from_waitlist_at`.
- Organizers can check in attendees by registration ID or `ticket_code` (`CF-XXXXXXXX`) and export CSV lists where values starting with `=`, `+`, `-`, `@`, `\t`, or `\r` are prefixed with `'` to prevent spreadsheet formula injection.

---

## 5. API Structure

Base prefix: `/api/v1` (plus `/health` and `/uploads/*`).

| Method & Path | Auth | Purpose |
|---|---|---|
| `GET /health` | Public | Service & database health check |
| `POST /api/v1/auth/register` | Public | Signup (`@vitstudent.ac.in`), initial interests, optional organizer request |
| `POST /api/v1/auth/login` | Public | Authenticate & issue Bearer JWT |
| `GET /api/v1/users/me` | User | Current profile, interests, organizer verification status |
| `PATCH /api/v1/users/me` | User | Update profile details |
| `PUT /api/v1/users/me/interests` | User | Replace preferred categories for `For You` |
| `POST /api/v1/users/me/request-organizer` | User | Request organizer verification from an existing student account |
| `GET /api/v1/users/me/saved-events` | User | List saved/bookmarked events |
| `GET /api/v1/users/me/registrations` | User | List user's registrations with ticket codes & waitlist position |
| `GET /api/v1/admin/organizers/pending` | Admin / Key | List pending organizer verification requests |
| `POST /api/v1/admin/organizers/{user_id}/verify` | Admin / Key | Approve or reject an organizer |
| `GET /api/v1/admin/allowlist` | Admin / Key | List externally pre-approved organizer emails |
| `POST /api/v1/admin/allowlist` | Admin / Key | Add email to allowlist (auto-approves pending matching user) |
| `DELETE /api/v1/admin/allowlist/{email}` | Admin / Key | Remove email from allowlist |
| `GET /api/v1/categories` | Public | List topic tabs with upcoming published event counts |
| `GET /api/v1/events/for-you` | User | Personalized feed ordered by most registered first |
| `GET /api/v1/events` | Optional User | Browse/filter events by category tab, search, dates, availability, sort |
| `POST /api/v1/events` | Verified Org | Create draft (or publish immediately if valid) |
| `GET /api/v1/events/{event_id}` | Optional User | Full event details (drafts restricted to owner/admin) |
| `PATCH /api/v1/events/{event_id}` | Owner Org | Update event details and/or replace links |
| `POST /api/v1/events/{event_id}/cover` | Owner Org | Upload validated cover image (JPEG/PNG/WebP) |
| `POST /api/v1/events/{event_id}/links` | Owner Org | Add a link to the event links section |
| `DELETE /api/v1/events/{event_id}/links/{link_id}` | Owner Org | Remove a link |
| `POST /api/v1/events/{event_id}/publish` | Owner Org | Publish a draft event (requires contact info) |
| `POST /api/v1/events/{event_id}/cancel` | Owner Org | Cancel an event with optional reason |
| `POST /api/v1/events/{event_id}/complete` | Owner Org | Mark published event as completed |
| `DELETE /api/v1/events/{event_id}` | Owner Org | Delete draft event (admins may delete any) |
| `POST /api/v1/events/{event_id}/save` | User | Idempotently bookmark an event |
| `DELETE /api/v1/events/{event_id}/save` | User | Remove bookmark |
| `POST /api/v1/events/{event_id}/register` | User | Register or join FIFO waitlist |
| `DELETE /api/v1/events/{event_id}/register` | User | Cancel registration (triggers FIFO waitlist promotion) |
| `GET /api/v1/events/{event_id}/registrations` | Owner Org | Search/filter participants + summary counts |
| `GET /api/v1/events/{event_id}/registrations/export` | Owner Org | Download spreadsheet-safe CSV |
| `POST /api/v1/events/{event_id}/registrations/{reg_id}/check-in` | Owner Org | Mark attendee checked in |
| `POST /api/v1/events/{event_id}/check-in-by-code` | Owner Org | Check in using ticket code (`CF-XXXXXXXX`) |
| `DELETE /api/v1/events/{event_id}/registrations/{reg_id}` | Owner Org | Remove participant (triggers waitlist promotion) |
| `GET /api/v1/organizer/events` | Verified Org | List organizer's own events across all statuses |
| `GET /api/v1/organizer/summary` | Verified Org | Dashboard metrics & check-in rate |

---

## 6. Key Design Decisions & Security

1. **Exact `@vitstudent.ac.in` validation**: Emails are trimmed, lowercased, and matched strictly on the exact domain portion after the final `@` to reject spoofing like `user@vitstudent.ac.in.evil.com`.
2. **External verification separated from signup**: Self-selecting `role="organizer"` never elevates privileges on its own; only an external allowlist or admin credential can approve hosting.
3. **Avoided deprecated `passlib` on Python 3.14**: Used `bcrypt` directly with cost factor 12.
4. **No N+1 queries on discovery cards**: `serialize_event_cards` fetches registration counts, waitlist counts, checked-in counts, saved counts, and current-user state in batched `GROUP BY` / `IN` queries.
5. **Safe file uploads**: Multipart cover uploads verify declared MIME type, file size limit, **and actual image magic bytes** (PNG/JPEG/WebP), store under randomized UUID filenames (preventing path traversal), and clean up replaced local files.
6. **Safe URL & CSV handling**: Event links accept only `http://` or `https://` schemes; CSV exports neutralize spreadsheet formula injection.
7. **UTC storage, IST display**: All timestamps are normalized to UTC in persistence (`ensure_utc` guards against SQLite returning naive datetimes), while `event_time_display` formats cleanly for `Asia/Kolkata` (VIT Vellore).
8. **Soft cancellation over destructive delete**: Cancelling events/registrations preserves records for auditability and waitlist handling.

---

## 7. Assumptions

- Single campus deployment (VIT Vellore), defaulting display formatting to `Asia/Kolkata` (`IST`).
- Email ownership verification (sending confirmation links / OTP via `@vitstudent.ac.in` inbox or Google OAuth Workspace SSO) is deferred out of this local backend MVP; domain format is enforced strictly at the API boundary.
- Each event belongs to one primary category tab (plus optional free-form `tags` for finer discovery).
- An event's cover image is either an uploaded local image (`/uploads/...`) or a trusted HTTPS URL.
- Free campus events (no ticketing payments or refunds).
- Waitlist notifications (email/WhatsApp/push on auto-promotion) are represented by returning `promoted_user_email` / `promoted_registration_id` so an external notification worker can hook in cleanly.

---

## 8. Future Production Enhancements

- **PostgreSQL + PgBouncer** for full multi-writer concurrency (`SELECT ... FOR UPDATE` is already wired for non-SQLite dialects).
- **Email/OAuth Verification** using Google Workspace SSO scoped to `hd=vitstudent.ac.in` or transactional OTP verification.
- **Object Storage (S3 / Cloudflare R2)** with presigned uploads and CDN delivery instead of local disk `/uploads`.
- **Async Notifications** (Celery/ARQ worker sending emails/push alerts on registration confirmation, waitlist promotion, and event cancellation/reminders).
- **Rate Limiting & Audit Logs** for auth endpoints and admin verification actions.
- **Refresh Tokens / Token Revocation** for tighter session control.
