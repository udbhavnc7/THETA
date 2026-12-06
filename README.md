# THETA — Financial Research Intelligence Platform

THETA is an evidence-first research platform for self-directed investors and independent researchers. It ingests SEC EDGAR filings, calculates financial metrics deterministically, and runs an adversarial AI debate between Bull and Bear analysts. An Evidence Auditor independently verifies every material claim; an Independent Judge scores the debate. Users can maintain versioned investment theses, receive monitoring alerts when new filings affect their assumptions, and replay historical research to benchmark AI quality.

---

## Architecture

```
┌────────────────────────────────────────────────────────┐
│  Browser                                               │
│  Next.js 14 (App Router · TypeScript · Tailwind CSS)   │
└────────────────────────┬───────────────────────────────┘
                         │  REST / SSE
┌────────────────────────▼───────────────────────────────┐
│  api — FastAPI (Python 3.12)                           │
│  Auth · Company · Research · Theses · Monitoring       │
└──────┬───────────────────────────┬─────────────────────┘
       │ SQL (asyncpg)             │ Enqueue jobs
┌──────▼──────┐           ┌────────▼────────────────────┐
│  db          │           │  worker — Celery 5          │
│  PostgreSQL  │           │  SEC ingestion              │
│  16          │           │  AI debate pipeline         │
└─────────────┘           │  Monitoring jobs            │
                          └──────┬──────────────────────┘
┌─────────────┐                  │
│  cache       │◄─────────────────┤  Broker / backend
│  Redis 7     │                  │
└─────────────┘           ┌──────▼──────────┐  ┌──────────────────┐
                          │  SEC EDGAR API  │  │  Anthropic       │
                          │  (public REST)  │  │  Claude API      │
                          └─────────────────┘  └──────────────────┘
```

### Services

| Service | Technology | Role |
|---|---|---|
| `next-app` | Next.js 14 | All UI pages and client-side state |
| `api` | Python 3.12 · FastAPI | Business logic, REST endpoints, auth |
| `worker` | Celery 5 | SEC ingestion, AI pipeline, monitoring |
| `db` | PostgreSQL 16 | All relational data |
| `cache` | Redis 7 | JWT denylist, response cache, Celery broker |
| `storage` | S3-compatible | Raw filing documents, agent archives |

### Key technology choices

| Concern | Choice |
|---|---|
| Frontend | Next.js 14 (App Router) + TypeScript |
| Backend | Python 3.12 + FastAPI + Pydantic |
| Database | PostgreSQL 16 (asyncpg driver) |
| Migrations | Alembic |
| Task queue | Celery 5 + Redis |
| AI provider | Anthropic Claude (claude-3-5-sonnet) |
| Financial data | SEC EDGAR REST API + XBRL |
| Auth | JWT (access + refresh) · bcrypt passwords |
| Styling | Tailwind CSS + shadcn/ui |
| Containers | Docker Compose |

---

## Repository Layout

```
THETA/
├── backend/          # Python/FastAPI application
├── frontend/         # Next.js application
├── docker/           # Dockerfiles and nginx configuration
├── docker-compose.yml
├── .env.example      # Environment variable template
├── .gitignore
└── README.md
```

---

## Getting Started

### Prerequisites

- [Docker Desktop](https://www.docker.com/products/docker-desktop/) 24+
- [Docker Compose](https://docs.docker.com/compose/) v2 (bundled with Docker Desktop)

### 1. Clone the repository

```bash
git clone https://github.com/your-org/theta.git
cd theta
```

### 2. Create your environment file

```bash
cp .env.example .env
```

Open `.env` and fill in the required values:

| Variable | Description |
|---|---|
| `DATABASE_URL` | PostgreSQL connection string |
| `REDIS_URL` | Redis connection string |
| `ANTHROPIC_API_KEY` | Your Anthropic API key |
| `SECRET_KEY` | Random 32-byte hex string for JWT signing |
| `EDGAR_USER_AGENT` | Identifies your app to SEC EDGAR (required by SEC policy) |
| `CORS_ORIGINS` | Comma-separated allowed origins for the API |

Generate a secure `SECRET_KEY`:

```bash
openssl rand -hex 32
```

### 3. Start all services

```bash
docker compose up --build
```

This starts PostgreSQL, Redis, the FastAPI API, the Celery worker, and the Next.js frontend. On first start, Alembic migrations run automatically.

### 4. Access the application

| Service | URL |
|---|---|
| Frontend | http://localhost:3000 |
| API | http://localhost:8000 |
| API docs (Swagger) | http://localhost:8000/docs |
| API docs (ReDoc) | http://localhost:8000/redoc |

### 5. Run tests

**Backend unit and integration tests:**

```bash
docker compose exec api pytest
```

**Frontend tests (Playwright):**

```bash
docker compose exec next-app npx playwright test
```

---

## Development Workflow

### Backend (FastAPI)

```bash
cd backend
python -m venv .venv
source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
uvicorn main:app --reload
```

### Frontend (Next.js)

```bash
cd frontend
npm install
npm run dev
```

### Database migrations

```bash
# Create a new migration after model changes
docker compose exec api alembic revision --autogenerate -m "describe your change"

# Apply pending migrations
docker compose exec api alembic upgrade head
```

---

## Security Notes

- All secrets are loaded from environment variables. Never commit `.env` to version control.
- The `.gitignore` excludes `.env` and all variants.
- SEC EDGAR's fair-access policy requires a descriptive `User-Agent` header; configure `EDGAR_USER_AGENT` before running any ingestion tasks.
- Passwords are hashed with bcrypt before storage. JWTs are short-lived (15 min) and backed by a Redis denylist on logout.

---

## License

Proprietary — all rights reserved.
