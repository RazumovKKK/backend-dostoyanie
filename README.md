# EduPlatform API

Backend for a school education platform, built with FastAPI and PostgreSQL. It
provides authentication and role-based access control, user profiles and an
administration panel, a class schedule, a full gradebook with homework and
submissions, an academic calendar, a curriculum (topic tree), news, a
configurable site footer, and in-app plus email notifications. Uploaded files
(homework attachments, voice messages, images) are stored in MinIO / S3.

The user-facing content (API messages, notification texts) is in Russian, as the
platform is aimed at Russian-speaking schools. Code, comments and documentation
are in English.

## Features

- JWT authentication (access + refresh tokens) with bcrypt password hashing.
- Role-based access: student, parent, teacher, administrator, deputy superadmin
  and superadmin, with granular per-administrator permissions.
- User profiles (name, contacts, class, subject, avatar, bio) and an admin panel
  with user CRUD and permission management.
- Class schedule with ad-hoc and recurring lessons, subjects and class groups.
- Gradebook: grades by category, attendance, homework and classwork,
  student submissions (files, links, voice messages) and teacher review.
- Academic calendar: academic years, quarters, breaks and holidays, with
  automatic generation of Russian public holidays and inter-quarter breaks.
- Curriculum: a per-subject, per-quarter tree of topics with attachments.
- News and a configurable contact footer.
- Notifications delivered both in-app (bell feed) and by email, including a
  background scheduler for daily digests and reminders.
- Object storage (MinIO / S3-compatible) for private homework files and public
  images, served through access-checking API endpoints.

## Tech stack

- Python 3.12
- FastAPI with automatic OpenAPI / Swagger documentation
- PostgreSQL 16
- SQLAlchemy 2.0 (async) with asyncpg
- Alembic for database migrations
- Pydantic v2 for validation and serialization
- python-jose and passlib (bcrypt) for JWT and password hashing
- APScheduler for background jobs
- MinIO / S3 (via aioboto3) for object storage
- Docker and Docker Compose for containerization
- nginx as a reverse proxy (optional, for production)
- pytest for tests

## Architecture

The Docker Compose stack runs the following services on a shared network:

- `api` - the FastAPI application.
- `worker` - the same image with the background scheduler enabled
  (`RUN_SCHEDULER=true`), so scheduled jobs run in exactly one process.
- `migrate` - a one-shot service that applies Alembic migrations on start.
- `db` - PostgreSQL.
- `minio` - object storage for uploaded files, not exposed publicly.
- `nginx` - reverse proxy and TLS termination (production).

## Project structure

```
backend-school/
├── app/
│   ├── main.py              FastAPI entrypoint and app wiring
│   ├── scheduler.py         background scheduler setup
│   ├── core/                config, roles, security (JWT, bcrypt)
│   ├── db/                  async engine, session, superadmin bootstrap
│   ├── models/              SQLAlchemy ORM models
│   ├── schemas/             Pydantic request/response schemas
│   ├── services/            business logic (gradebook, schedule, notifications, ...)
│   └── api/
│       ├── deps.py          dependencies (auth, permission guards)
│       └── routes/          route modules per domain
├── alembic/                 migrations
├── scripts/                 entrypoint and maintenance scripts
├── nginx/                   reverse-proxy configuration
├── tests/                   pytest suite (in-memory SQLite)
├── Dockerfile
├── docker-compose.yml
├── requirements.txt
├── .env.example
└── README.md
```

## Getting started

### 1. Configure the environment

```bash
cp .env.example .env
```

Edit `.env` and set at least `POSTGRES_PASSWORD`, `SECRET_KEY`, the
`FIRST_SUPERADMIN_*` values and `CORS_ORIGINS`. Generate a strong secret key:

```bash
openssl rand -hex 32
```

### 2. Run with Docker Compose

```bash
docker compose up -d --build
```

On the first start the stack brings up PostgreSQL and MinIO, applies Alembic
migrations, creates the initial superadmin from `.env`, and serves the API on
port 8000.

### 3. Verify

- API documentation: `http://localhost:8000/api/v1/docs`
- Health check: `http://localhost:8000/health`
- Default superadmin login: the `FIRST_SUPERADMIN_EMAIL` /
  `FIRST_SUPERADMIN_PASSWORD` from your `.env` (change the password after the
  first login).

### Running without Docker (development)

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
# start PostgreSQL locally and set POSTGRES_HOST=localhost in .env
alembic upgrade head
uvicorn app.main:app --reload
```

## Configuration

All settings are read from environment variables (see `app/core/config.py` and
`.env.example`). The most important ones:

| Variable | Description |
|---|---|
| `POSTGRES_USER` / `POSTGRES_PASSWORD` / `POSTGRES_DB` | Database credentials |
| `POSTGRES_HOST` / `POSTGRES_PORT` | Database location |
| `SECRET_KEY` | Secret used to sign JWTs (use a long random string) |
| `ACCESS_TOKEN_EXPIRE_MINUTES` / `REFRESH_TOKEN_EXPIRE_DAYS` | Token lifetimes |
| `FIRST_SUPERADMIN_EMAIL` / `FIRST_SUPERADMIN_PASSWORD` / `FIRST_SUPERADMIN_FULL_NAME` | Bootstrap superadmin created on first start |
| `CORS_ORIGINS` | Comma-separated list of allowed origins (do not use `*` with credentials) |
| `PUBLIC_BASE_URL` | Public frontend URL used in email links |
| `SMTP_*` | SMTP settings; leave `SMTP_HOST` empty to only log emails |
| `RUN_SCHEDULER` | Enable the background scheduler in this process (true for the worker) |
| `S3_ENDPOINT_URL` / `S3_ACCESS_KEY` / `S3_SECRET_KEY` | Object storage connection |
| `S3_BUCKET` / `S3_PUBLIC_BUCKET` | Private and public buckets |
| `S3_MAX_UPLOAD_MB` | Maximum upload size |

## Database migrations

```bash
alembic upgrade head                              # apply all migrations
alembic revision --autogenerate -m "message"      # create a new migration
```

Inside the Docker stack, the `migrate` service runs `alembic upgrade head`
automatically before the API starts.

## API overview

The full interactive documentation is available at `/api/v1/docs`. Endpoints are
grouped by domain under `/api/v1`:

- `auth` - registration, login, token refresh, current user.
- `users` and `profiles` - user listing and profile management.
- `admin` - user CRUD, role assignment and permission management.
- `schedule` - subjects, class groups, lessons and lesson series.
- `gradebook` - grades, attendance, homework, submissions and class statistics.
- `academic` - academic years, quarters, breaks and holidays.
- `curriculum` - the per-subject topic tree and its attachments.
- `news` and `footer` - site content.
- `notifications` - the in-app notification feed.
- `media` - public serving of uploaded images.

### Roles and permissions

| Role | Description |
|---|---|
| `student` | Registers themselves; sees their own profile, schedule, homework and grades |
| `parent` | Registers themselves; sees their linked children's data |
| `teacher` | Manages the gradebook and homework for their own lessons |
| `admin` | Has exactly the granular permissions granted to them |
| `deputy_admin` | Manages regular administrators; cannot manage superadmins |
| `superadmin` | Full access, including managing other superadmins |

Granular administrator permissions (see `app/core/roles.py`) include
`view_users`, `create_users`, `edit_users`, `delete_users`, `assign_roles` and
`manage_admins`. They are assigned via
`PUT /api/v1/admin/users/{id}/permissions`.

## Scheduled jobs

When `RUN_SCHEDULER=true` (the `worker` service), the platform runs daily jobs:
a morning digest of the next day's lessons, homework due-date reminders, and a
September reminder for admins to set up the academic calendar.

## Tests

The suite consists of lightweight unit tests for the core logic (password
hashing, JWT tokens, roles and permissions, request validation). They run
in-process and need no database or external services:

```bash
pip install -r requirements.txt
pytest -v
```

## Deployment

For production, run the stack behind nginx and terminate TLS with certificates
from Let's Encrypt. Set your domain in `nginx/conf.d/default.conf`, mount the
certificates, and point your DNS `A` records at the server. See `nginx/` and
`docker-compose.yml` for the reverse-proxy configuration.

## Maintenance

`scripts/cleanup_media.py` removes all uploaded media and the related database
records (useful before going to production with a clean dataset):

```bash
docker compose exec api python scripts/cleanup_media.py --yes
```

## License

Released under the MIT License. See [LICENSE](LICENSE).
