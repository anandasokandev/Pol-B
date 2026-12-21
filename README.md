# Pol-B — Production-Ready FastAPI Backend

A modular, scalable, and maintainable **FastAPI** backend foundation built for enterprise applications and SaaS products.

## 1. Architecture Overview

This project follows a **Feature-Based Modular Monolith** architecture with strict layered separation of concerns:

- **Router (`router.py`)**: HTTP request/response handling, OpenAPI metadata, and dependency injection.
- **Service (`service.py`)**: Business rules, domain validation, and explicit transaction boundaries.
- **Repository (`repository.py`)**: Encapsulated SQLAlchemy 2.0 async queries (with `selectinload` to prevent N+1 queries).
- **Model (`models.py`)**: SQLAlchemy ORM models with UUID primary keys and UTC timestamps.
- **Schema (`schemas.py`)**: Pydantic v2 request/response validation and serialization.

Cross-cutting concerns (`config`, `security`, `exceptions`, `logging`, `middleware`, `redis`, `rate_limit`) live in `app/core/`, while shared helpers live in `app/common/` and `app/db/`.

## 2. Directory Structure

```text
Pol-B/
├── app/
│   ├── api/
│   │   ├── dependencies.py      # Auth & RBAC FastAPI dependencies
│   │   └── v1/router.py         # API v1 root router
│   ├── common/                  # Constants, enums, pagination, responses, utils
│   ├── core/                    # Config, security, exceptions, logging, middleware, redis
│   ├── db/                      # Base, mixins, async session & engine
│   ├── modules/
│   │   ├── auth/                # Registration, login, JWT rotation, revocation, password change
│   │   └── users/               # User CRUD, activation, retention-based deletion, RBAC
│   └── main.py                  # FastAPI factory, lifespan, /health/live, /health/ready
├── migrations/                  # Alembic async migrations
├── scripts/
│   └── create_admin.py          # Interactive CLI to create an initial administrator
├── tests/
│   ├── unit/                    # Pure unit tests (no DB required)
│   └── integration/             # API & DB integration tests (isolated PostgreSQL test DB)
├── .github/workflows/ci.yml     # GitHub Actions CI pipeline
├── .env.example
├── .pre-commit-config.yaml
├── alembic.ini
├── pyproject.toml
└── uv.lock
```

## 3. Technology Stack

- **Python 3.12+** & **uv**
- **FastAPI** & **Uvicorn**
- **PostgreSQL**, **SQLAlchemy 2.0 (Async)**, **AsyncPG**, **Alembic**
- **Pydantic v2** & **Pydantic Settings**
- **PyJWT** & **Argon2** (`argon2-cffi`)
- **Redis** (optional caching & distributed rate limiting)
- **Pytest**, **HTTPX**, **Ruff**, **pre-commit**, **GitHub Actions**

## 4. Prerequisites

- Python 3.12 or higher
- [uv](https://docs.astral.sh/uv/) package manager
- PostgreSQL 15+ (local or externally hosted)
- Redis (optional, only if `REDIS_ENABLED=true`)

## 5. Setup & Installation

```bash
# 1. Create virtual environment and install dependencies
uv sync

# 2. Copy environment template and configure values
cp .env.example .env
```

### PostgreSQL Configuration

Create your development and isolated test databases in PostgreSQL:

```sql
CREATE DATABASE pol_crm;
CREATE DATABASE pol_crm_test;
```

Update `DATABASE_*` and `TEST_DATABASE_URL` in `.env` accordingly.

## 6. Database Migrations

```bash
# Apply all migrations
uv run alembic upgrade head

# Create a new migration after modifying models
uv run alembic revision --autogenerate -m "describe_change"

# Rollback one migration
uv run alembic downgrade -1
```

## 7. Running the Application

### Development Server (Hot Reload)

```bash
uv run uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
```

### API Documentation

When `ENVIRONMENT` is not `production`:
- **Swagger UI**: `http://localhost:8000/docs`
- **ReDoc**: `http://localhost:8000/redoc`
- **OpenAPI JSON**: `http://localhost:8000/openapi.json`

### Health Checks

- **Liveness**: `GET /health/live`
- **Readiness**: `GET /health/ready`

## 8. Creating an Administrator

```bash
uv run python -m scripts.create_admin --email admin@example.com --full-name "System Admin"
```

## 9. Testing & Code Quality

```bash
# Run all tests (requires isolated PostgreSQL test DB for integration tests)
uv run pytest -v

# Run only unit tests (no DB required)
uv run pytest tests/unit -v

# Lint and format with Ruff
uv run ruff check .
uv run ruff format --check .

# Auto-fix lint issues and format code
uv run ruff check --fix .
uv run ruff format .
```

## 10. Production Deployment (Linux + systemd + Nginx)

1. Set `ENVIRONMENT=production`, `DEBUG=false`, `LOG_FORMAT=json`, and a strong `SECRET_KEY` in `.env`.
2. Run migrations: `uv run alembic upgrade head`.
3. Create a systemd unit `/etc/systemd/system/pol-b.service`:

```ini
[Unit]
Description=Pol-B FastAPI Backend
After=network.target postgresql.service

[Service]
User=www-data
Group=www-data
WorkingDirectory=/opt/pol-b
EnvironmentFile=/opt/pol-b/.env
ExecStart=/opt/pol-b/.venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8000 --workers 4
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
```

4. Reverse proxy with Nginx:

```nginx
server {
    listen 80;
    server_name api.example.com;

    location / {
        proxy_pass http://127.0.0.1:8000;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
    }
}
```

> **Note on Rate Limiting**: When `REDIS_ENABLED=false`, rate limiting uses an in-memory per-worker store. In multi-worker deployments (`--workers > 1`), enable Redis (`REDIS_ENABLED=true`) for accurate distributed rate limiting.

## 11. Adding a New Business Module

1. Create `app/modules/<feature>/` with `__init__.py`, `models.py`, `schemas.py`, `repository.py`, `service.py`, and `router.py`.
2. Inherit from `UUIDPrimaryKeyMixin`, `TimestampMixin`, and `Base` in `models.py`.
3. Register the module's `router` in `app/api/v1/router.py`.
4. Import the new models in `migrations/env.py` so Alembic detects schema changes.
5. Generate and apply a migration (`uv run alembic revision --autogenerate -m "add_<feature>"`).
6. Add unit and integration tests under `tests/unit/` and `tests/integration/`.
