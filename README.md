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
                          │  SEC EDGAR API  │  │  Groq API        │
                          │  (public REST)  │  │  Llama models)  │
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
| AI provider | Groq (openai/gpt-oss-120b, free tier) |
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
| `GROQ_API_KEY` | Your Groq API key (free, from https://console.groq.com/keys) — paste it into the repo-root `.env` locally, or into Render's `GROQ_API_KEY` env var in production. Never commit it |
| `LLM_PROVIDER` | `groq` (default), `auto`, `gemini`, `anthropic`, or `mock` |
| `GROQ_MODEL` | Optional model override, default `openai/gpt-oss-120b` |
| `GROQ_TPM_LIMIT` | Free-tier tokens-per-minute budget used to pace debate requests, default `8000` |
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

## Deploying to Render

The repository ships a [Render Blueprint](https://render.com/docs/blueprint-spec)
(`render.yaml`) that provisions the **API, PostgreSQL, and Redis** on Render's
free tier using **native Python 3.12** (pinned — the project's dependencies do
not support Render's 3.14 default).

### One-click deploy

1. Open **<https://render.com/deploy?repo=https://github.com/udbhavnc7/THETA>**
2. Sign in to Render and connect GitHub if prompted.
3. When asked, paste your **`GROQ_API_KEY`** — get a free one at
   <https://console.groq.com/keys> (`SECRET_KEY` is generated automatically).
   On later deploys it lives under **theta-api → Environment**; never commit it.
4. Click **Apply** — Render creates `theta-db`, `theta-redis`, and `theta-api`,
   runs all Alembic migrations on first boot, and starts the API.

### What gets deployed

| Resource | Type | Plan | Notes |
|---|---|---|---|
| `theta-api` | Web service (Python) | Free | FastAPI + in-process Celery worker |
| `theta-db` | PostgreSQL 16 | Free | Private network only |
| `theta-redis` | Key Value (Redis) | Free | Private network only |

### Verify the deployment

```bash
# Health probe (no auth required)
curl https://theta-api.onrender.com/health

# API liveness + Swagger UI
curl https://theta-api.onrender.com/api/v1/ping
open https://theta-api.onrender.com/docs
```

The current live instance is **<https://theta-api-mgz8.onrender.com>**; `/`
serves the UI and `/docs` the OpenAPI explorer.

### Selected API endpoints

| Endpoint | Purpose |
|---|---|
| `POST /api/v1/companies/{id}/ingest` | Fetch EDGAR filings + XBRL facts on demand (inline fallback) |
| `POST /api/v1/companies/filings/{id}/parse` | Parse and persist narrative filing sections inline |
| `GET /api/v1/companies/{id}/fundamentals` | Annual facts, deterministic ratios and a grounded company brief |
| `GET /api/v1/research/{id}` | Analysis status, agent runs and final verdict |
| `GET /api/v1/research/{id}/messages` | Full Bull/Bear debate transcript (openings, rebuttals, closings) |
| `GET /api/v1/research/{id}/claims` | Claim ledger with verification status and evidence |
| `GET /api/v1/research/{id}/judge` | Independent judge report and score breakdown |
| `POST /api/v1/research/{id}/run` | Run or retry a debate (Celery worker when connected, inline otherwise) |
| `GET /api/v1/theses/{id}/analyses` | Every debate linked to an immutable thesis version |

### Free-tier caveats

- Web services spin down after ~15 minutes of inactivity and cold start on the
  next request (first request may take ~50 seconds).
- Free Postgres instances expire **30 days** after creation; upgrade or take a
  backup before then.
- Render does not offer free standalone background workers, so `start.sh` runs
  the Celery worker inside the web service. Set `DISABLE_CELERY_WORKER=1` only
  if you deliberately want queue-only mode. On a paid plan you can split the
  worker into a dedicated `type: worker` service.
- API endpoints ping for a live worker before queueing; ingestion and debates
  fall back to in-process execution when no worker answers, so the free tier
  stays functional even if the worker is restarting.
- Opening a company with no SEC data starts ingestion automatically, and
  re-selecting an already-saved but empty company retries it. Large issuers
  can take a minute or two to appear.
- Interactive work (debates, ingestion, monitoring) uses a `priority` queue
  that the worker reads before the filing-parse backlog, so a new debate is
  not stuck behind hundreds of older parse tasks.
- The Groq free tier allows 8K tokens per minute; the LLM client paces
  requests against that window, so a full debate takes roughly 10–15 minutes.
- The Groq free tier also caps usage at 200K tokens per day. A full debate
  uses most of that allowance, so expect one or two debates per day; the
  quota resets automatically and the debate page says when it is exhausted.
- The Next.js frontend is served by the same Render web service: `frontend/`
  is exported statically (`output: "export"`) and copied to `backend/static`,
  which FastAPI mounts at `/`. One URL serves both the UI and the API.
  To rebuild the UI: `cd frontend && NEXT_EXPORT=1 npm run build` (PowerShell:
  `$env:NEXT_EXPORT='1'; npm run build`) then copy `frontend/out` to
  `backend/static`.

### Manual deployment (without the Blueprint)

1. Create a **PostgreSQL** instance and a **Key Value** instance in Render.
2. Create a **Web Service** from this repository:
   - Runtime: **Python 3.12.11**
   - Root directory: `backend`
   - Build command: `pip install -r requirements.txt`
   - Start command: `bash start.sh`
   - Health check path: `/health`
3. Set the environment variables listed in `.env.example` (`DATABASE_URL` and
   `REDIS_URL` from the Render resources, plus `GROQ_API_KEY` (and
   `LLM_PROVIDER=groq`, `GROQ_MODEL=openai/gpt-oss-120b`),
   `SECRET_KEY`, `EDGAR_USER_AGENT`, `CORS_ORIGINS`, `ENVIRONMENT=production`,
   `DEBUG=false`, `ENABLE_DOCS=true`). `DATABASE_URL` may
   use Render's standard `postgresql://` scheme; the app automatically adds the
   `asyncpg` driver.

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
