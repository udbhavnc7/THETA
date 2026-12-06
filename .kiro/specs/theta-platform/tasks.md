# Implementation Plan: THETA Platform

## Overview

This plan implements the THETA financial research intelligence platform across seven phases: Data Foundation, Company Intelligence, AI Research Committee, Thesis Management, Continuous Monitoring, Historical Evaluation, and Production Launch. Each phase builds on the previous and delivers working, testable functionality.

## Tasks

## Phase 1 — Data Foundation

- [x] 1.1 Initialize monorepo structure with `/backend`, `/frontend`, `/docker` directories and root `README.md`
  _Requirements: 6.1_

- [x] 1.2 Create `docker-compose.yml` with services: `api`, `worker`, `db` (PostgreSQL 16), `cache` (Redis 7)
  _Requirements: 6.1_

- [x] 1.3 Scaffold FastAPI application in `backend/main.py` with health check endpoint, CORS configuration, and pydantic-settings config in `backend/config.py`
  _Requirements: 17.6_

- [x] 1.4 Set up SQLAlchemy async engine, session factory, and Alembic for migrations in `backend/database.py`
  _Requirements: 6.2_

- [x] 1.5 Write and apply Alembic migrations for Phase 1 tables: `companies`, `securities`, `filings`, `filing_sections`, `financial_facts`, `financial_calculations`
  _Requirements: 6.2, 3.3, 4.5_

- [x] 1.6 Implement SEC EDGAR API client in `backend/sec_ingestion/edgar_client.py` with rate limiting (10 req/s), compliant User-Agent header, and exponential backoff (3 retries)
  _Requirements: 6.3, 6.4_

- [x] 1.7 Implement company search endpoint `GET /api/v1/companies/search` that queries EDGAR's company search API and returns ranked matches with CIK, name, ticker, and exchange
  _Requirements: 1.1, 1.2, 1.5_

- [x] 1.8 Implement company resolution and persistence: on first select, resolve CIK and persist to `companies` and `securities` tables; handle multi-match disambiguation (Requirement 1.4)
  _Requirements: 1.3, 1.4_

- [x] 1.9 Implement Celery application in `backend/celery_app.py` and the `ingest_company` task that fetches submissions, filing metadata, and XBRL company facts from EDGAR
  _Requirements: 6.1, 6.5, 6.6_

- [x] 1.10 Implement XBRL facts normalizer in `backend/sec_ingestion/xbrl_normalizer.py` that maps XBRL tags to `financial_facts` rows with all required fields including XBRL extension handling
  _Requirements: 6.2, 6.5_

- [x] 1.11 Implement filing section parser in `backend/filings/section_parser.py` that extracts named sections (MD&A, Risk Factors, Financial Statements) from 10-K and 10-Q HTML/SGML documents
  _Requirements: 5.3_

- [x] 1.12 Implement the financial calculation engine in `backend/financial_engine/calculator.py` with all 11 required metrics, formula recording, and edge-case handling (zero denominator, missing input, period mismatch, restatement)
  _Requirements: 4.1, 4.2, 4.3, 4.4, 4.5_

- [x] 1.13 Write unit tests for the financial calculation engine covering: all formulas with valid inputs, zero-denominator cases, missing-input cases, and period-mismatch cases (minimum 50 test cases)
  _Requirements: 4.3, 4.4_

- [x] 1.14 Write property-based tests (pytest-hypothesis) for financial calculation determinism, growth metric invertibility, and missing-input handling completeness
  _Requirements: 4.1, 4.3_ — **Property Tests 1, 2, 3**

- [~] 1.15 Write integration tests for the SEC ingestion pipeline against a local PostgreSQL testcontainer, verifying that financial facts are stored with all required metadata fields
  _Requirements: 6.2, 6.6_

---

## Phase 2 — Company Intelligence

- [x] 2.1 Implement `GET /api/v1/companies/{id}` endpoint returning company profile; display labeled placeholder for missing EDGAR fields (never fabricate)
  _Requirements: 2.1, 2.3_

- [x] 2.2 Implement `GET /api/v1/companies/{id}/financials` endpoint with annual/quarterly toggle, returning financial facts with full metadata (metric, tag, value, unit, period, accession number, source URL)
  _Requirements: 3.1, 3.2, 3.3, 3.5_

- [x] 2.3 Implement restatement detection: when a later filing restates a value, flag `restated=True` in `financial_facts` and surface both values via the financials endpoint
  _Requirements: 3.4_

- [x] 2.4 Implement `GET /api/v1/companies/{id}/calculations` endpoint returning computed financial ratios with formula ID, input fact references, computed value, unit, and timestamp
  _Requirements: 4.1, 4.2_

- [x] 2.5 Implement `GET /api/v1/companies/{id}/filings` endpoint listing filings with type, accession number, filing date, and reporting period
  _Requirements: 5.1, 5.2_

- [x] 2.6 Implement `GET /api/v1/filings/{id}/sections` endpoint returning parsed filing sections with section name and text, supporting section-level search
  _Requirements: 5.3, 5.4_

- [x] 2.7 Implement Research Snapshot creation in `backend/research/snapshot_builder.py`: freeze company profile, financial facts, calculations, filing metadata, evidence references, model version, and prompt versions into an immutable JSON blob stored in `research_snapshots`
  _Requirements: 7.1, 7.2, 7.3, 7.5_

- [~] 2.8 Add a database-level constraint (trigger or application guard) that prevents any UPDATE or DELETE on the `research_snapshots` table
  _Requirements: 7.3_

- [x] 2.9 Scaffold Next.js 14 app in `/frontend` with Tailwind CSS, shadcn/ui, and TypeScript; configure API base URL via environment variable
  _Requirements: 15.1_

- [x] 2.10 Build Company Search page (`/discover`) with debounced search input, results list showing name/ticker/exchange, and navigation to Company page
  _Requirements: 1.1, 1.2_

- [x] 2.11 Build Company Overview page (`/companies/[id]`) showing profile fields, with labeled "Data unavailable" placeholders for missing fields
  _Requirements: 2.1, 2.2, 2.3_

- [x] 2.12 Build Financial Statements page (`/companies/[id]/financials`) with annual/quarterly toggle, four-period side-by-side view, per-cell source inspection drawer
  _Requirements: 3.1, 3.2, 3.3, 3.6_

- [x] 2.13 Build Filing Explorer page (`/companies/[id]/filings`) with filing list, section navigation, and in-document text search
  _Requirements: 5.1, 5.2, 5.3, 5.4_

- [~] 2.14 Write API integration tests for all Phase 2 endpoints using pytest and a test database
  _Requirements: 2.1, 3.1, 4.1, 5.1_

- [~] 2.8 Add a database-level constraint (trigger or application guard) that prevents any UPDATE or DELETE on the `research_snapshots` table
  _Requirements: 7.3_

---

## Phase 3 — AI Research Committee

- [x] 3.1 Write and apply Alembic migrations for Phase 3 tables: `research_analyses`, `research_snapshots` (if not already created), `agent_runs`, `debate_messages`, `claims`, `evidence_references`, `verification_results`, `judge_reports`, `model_versions`
  _Requirements: 8.8, 9.1, 10.6, 11.6_

- [x] 3.2 Define all Pydantic schemas in `backend/agents/schemas.py`: `AgentInput`, `AnalystOutput`, `ClaimDraft`, `Argument`, `CounterArgument`, `AuditorOutput`, `VerificationResult`, `JudgeOutput`
  _Requirements: 8.6, 10.7, 11.8_

- [x] 3.3 Implement the Anthropic Claude API client wrapper in `backend/agents/claude_client.py` with retry logic (3 attempts, exponential backoff), structured JSON output mode, and prompt/document separation
  _Requirements: 17.2, 17.3, 18.3_

- [x] 3.4 Implement prompt injection prevention: wrap all filing content in `<source_document>` XML delimiters with accession number and type attributes; include agent instructions to treat inner content as external data only
  _Requirements: 17.2, 17.3_

- [x] 3.5 Implement Bull Analyst agent in `backend/agents/bull_agent.py` with system prompt covering financial strengths, growth, competitive advantages, catalysts, and mandatory negative-evidence acknowledgment; validate output with Pydantic
  _Requirements: 8.3, 8.6, 8.9_

- [x] 3.6 Implement Bear Analyst agent in `backend/agents/bear_agent.py` with system prompt covering weaknesses, risks, declining metrics, competitive threats, and mandatory positive-evidence acknowledgment; validate output with Pydantic
  _Requirements: 8.4, 8.6, 8.9_

- [x] 3.7 Implement debate orchestration Celery chain in `backend/debate/orchestrator.py`: opening (Bull + Bear in parallel chord) → exchange → rebuttals (chord) → closings (chord) → auditor → judge; write each stage to `debate_messages`
  _Requirements: 8.2, 8.5_

- [x] 3.8 Implement Claim extraction and Claim Ledger writer in `backend/debate/claim_extractor.py`: parse `AnalystOutput.claims`, classify each into one of the eight categories, persist to `claims` with status `pending`, enforce append-only (no updates to existing rows)
  _Requirements: 9.1, 9.2, 9.3, 9.4_

- [x] 3.9 Implement Evidence Auditor agent in `backend/verification/auditor_agent.py` with verification process (extract → type → retrieve source → check period → compare values → context → contradictions → result), authority hierarchy, and Pydantic output validation with two-retry fallback
  _Requirements: 10.1, 10.2, 10.3, 10.4, 10.5, 10.6, 10.7_

- [x] 3.10 Implement Independent Judge agent in `backend/judging/judge_agent.py` with weighted scoring rubric (accuracy 30%, evidence 25%, reasoning 20%, counterargument 15%, uncertainty 10%), all required output fields, draw/inconclusive outcome support, and Pydantic validation with two-retry fallback
  _Requirements: 11.1, 11.2, 11.3, 11.4, 11.5, 11.6, 11.7, 11.8_

- [x] 3.11 Implement `POST /api/v1/research` endpoint: create `research_analyses` record, build Research Snapshot, enqueue `run_debate` Celery task, return `analysis_id` and status URL
  _Requirements: 7.1, 8.1_

- [x] 3.12 Implement `GET /api/v1/research/{id}` and `GET /api/v1/research/{id}/report` endpoints returning analysis status, agent run summaries, and full report when complete
  _Requirements: 8.8_

- [x] 3.13 Implement `GET /api/v1/research/{id}/claims` endpoint returning the full Claim Ledger with verification statuses
  _Requirements: 9.5_

- [x] 3.14 Implement `GET /api/v1/research/{id}/verification` and `GET /api/v1/claims/{id}` endpoints returning Auditor results and single-claim detail
  _Requirements: 10.6_

- [x] 3.15 Implement `GET /api/v1/research/{id}/judge` endpoint returning the Judge report with all required fields; include disclaimer text in the response body
  _Requirements: 11.6, 11.7_

- [x] 3.16 Build Debate Room page (`/debate/[analysisId]`) with: timeline of debate stages, Claim Ledger table with verification status badges, Auditor results panel, Judge verdict card with disclaimer
  _Requirements: 9.5, 11.7_

- [~] 3.17 Implement Server-Sent Events (SSE) endpoint `GET /api/v1/research/{id}/stream` to push analysis status updates to the frontend so users see live progress without polling
  _Requirements: 8.5_ — **Already implemented in `research/router.py` as `research_analysis_stream`** (SSE template with initial event + keepalive events). Frontend event handling can be added in a follow-up.

- [~] 3.18 Write property-based tests for Research Snapshot immutability and Claim Ledger append-only invariants
  _Requirements: 7.3, 9.4_ — **Property Tests 4, 5**

- [~] 3.19 Write property-based tests for verification status exhaustiveness: for any claim processed by the Auditor, the status must be exactly one of the six allowed values
  _Requirements: 10.3_ — **Property Test 6**

- [~] 3.20 Write integration tests for the full debate pipeline: mock Claude API, verify correct Celery task sequencing, claim creation, verification status updates, and judge report persistence
  _Requirements: 8.5, 9.1, 10.1, 11.6_

---

## Phase 4 — Thesis Management

- [~] 4.1 Write and apply Alembic migrations for Phase 4 tables: `theses`, `thesis_versions`, `thesis_assumptions`
  _Requirements: 12.1, 12.3_

- [~] 4.2 Implement `POST /api/v1/theses` endpoint: create thesis and first `thesis_versions` record (immutable) with all required fields; link to company and user
  _Requirements: 12.1, 12.2_

- [~] 4.3 Implement `PATCH /api/v1/theses/{id}` endpoint: create new `thesis_versions` record storing previous version, updated content, timestamp, and change reason; never modify existing version rows
  _Requirements: 12.3_

- [~] 4.4 Implement `GET /api/v1/theses/{id}/history` endpoint returning all versions in chronological order with per-version change reason and timestamp
  _Requirements: 12.4_

- [~] 4.5 Implement thesis-analysis association: allow `POST /api/v1/research` to accept optional `thesis_version_id`, linking the resulting analysis to that thesis snapshot
  _Requirements: 12.5_

- [~] 4.6 Implement thesis status state machine in `backend/theses/status.py` enforcing valid transitions between: Draft → Under Review → Active → Strengthened/Weakened → Invalidated/Archived
  _Requirements: 12.2_

- [~] 4.7 Build My Theses page (`/theses`) with list grouped by status and links to create a new thesis from company page and from research results page
  _Requirements: 12.7_

- [~] 4.8 Build Thesis Detail page (`/theses/[id]`) showing current assumptions, catalysts, invalidation conditions, status badge, and version history timeline
  _Requirements: 12.3, 12.4_

- [~] 4.9 Build Thesis Create/Edit form with fields for positive/negative assumptions, investment horizon, catalysts, and invalidation conditions; require change reason on edit
  _Requirements: 12.1, 12.3_

- [~] 4.10 Write integration tests for thesis CRUD: create, update (verify new version created, old version unchanged), history retrieval, and status transitions
  _Requirements: 12.3, 12.4, 12.6_

---

## Phase 5 — Continuous Monitoring

- [~] 5.1 Write and apply Alembic migrations for Phase 5 tables: `watchlists`, `monitoring_events`, `notifications`
  _Requirements: 13.3, 13.4_

- [~] 5.2 Implement `POST /monitoring/companies` and `DELETE /monitoring/companies/{id}` endpoints to manage the user's watchlist
  _Requirements: 13.1_

- [~] 5.3 Implement Celery beat periodic task `check_new_filings` that runs hourly, queries EDGAR for each watched company, and identifies filings with an acceptance timestamp newer than the last ingestion
  _Requirements: 13.1_

- [~] 5.4 Implement the thesis comparison engine in `backend/monitoring/thesis_comparator.py`: for each newly ingested filing, extract relevant financial facts and management disclosures, compare against active thesis assumptions, and produce a structured diff
  _Requirements: 13.2, 13.7_

- [~] 5.5 Implement Monitoring Event creation: when a meaningful change is detected, persist to `monitoring_events` with accession number, affected assumption, change type, previous value, new value, and detection timestamp
  _Requirements: 13.3_

- [~] 5.6 Implement notification dispatch in `backend/notifications/dispatcher.py`: on Monitoring Event creation, write a `notifications` row and (optionally) send email via a configured SMTP provider
  _Requirements: 13.4_

- [~] 5.7 Add a guard in `check_new_filings` and `thesis_comparator.py` that explicitly prevents any write to `theses` or `thesis_versions` tables
  _Requirements: 13.5_

- [~] 5.8 Implement `GET /api/v1/monitoring/events` endpoint returning events for the user, and `POST /monitoring/events/{id}/dismiss` for dismissal
  _Requirements: 13.6_

- [~] 5.9 Build Monitoring page (`/monitoring`) with event feed showing new filing source, affected assumption, and change description; include dismiss and "update thesis" action buttons
  _Requirements: 13.4, 13.6_

- [~] 5.10 Write integration tests for monitoring: simulate a new filing ingestion, verify Monitoring Event creation, verify thesis versions are not modified, verify notification is written
  _Requirements: 13.3, 13.5_

---

## Phase 6 — Historical Evaluation

- [~] 6.1 Write and apply Alembic migrations for Phase 6 tables: `evaluation_runs`
  _Requirements: 14.5_

- [~] 6.2 Implement `POST /api/v1/historical/replay` endpoint: accept company ID, historical analysis date, and cutoff date; validate that cutoff is in the past; enqueue `run_historical_replay` Celery task
  _Requirements: 14.1_

- [~] 6.3 Implement `run_historical_replay` Celery task in `backend/historical_lab/replay_runner.py`: build Research Snapshot filtered to filings with EDGAR acceptance timestamp ≤ cutoff; record source timestamps, filing timestamps, retrieval timestamps, data version, model version, and prompt version
  _Requirements: 14.2, 14.3, 14.4_

- [~] 6.4 Implement cutoff enforcement guard: reject any financial fact or filing whose publication timestamp is after the specified cutoff before it can enter the Historical Replay snapshot
  _Requirements: 14.4_

- [~] 6.5 Implement evaluation metrics calculator in `backend/historical_lab/evaluator.py`: compute Bull/Bear argument quality, claim accuracy, citation accuracy, Judge consistency, and forecast calibration; persist to `evaluation_runs`
  _Requirements: 14.5_

- [~] 6.6 Implement replay reproducibility: given the same inputs, model version, and prompt version, `run_historical_replay` must produce structurally identical Research Snapshots and agent inputs
  _Requirements: 14.6_

- [~] 6.7 Implement limitation documentation: when evaluation metrics require ground-truth data not available at the cutoff, write an explicit limitation note in `evaluation_runs.limitations`
  _Requirements: 14.7_

- [~] 6.8 Build Historical Lab page (`/historical`) with replay configuration form (company, analysis date, cutoff date), evaluation results dashboard showing all metrics, and limitations panel
  _Requirements: 14.1, 14.5, 14.7_

- [~] 6.9 Write property-based tests for historical cutoff enforcement: generate arbitrary sets of filings with random timestamps and verify that all filings in the resulting snapshot predate the cutoff
  _Requirements: 14.2, 14.4_ — **Property Test 7**

- [~] 6.10 Write integration tests for Historical Replay: create a snapshot with a past cutoff, verify no post-cutoff filings are included, run the pipeline, and verify evaluation metrics are persisted
  _Requirements: 14.2, 14.4, 14.5_

---

## Phase 7 — Production Launch

- [~] 7.1 Write and apply Alembic migrations for Phase 7 tables: `users`, `subscriptions`
  _Requirements: 15.1, 16.1_

- [~] 7.2 Implement user registration endpoint `POST /auth/register` with bcrypt password hashing and email uniqueness enforcement
  _Requirements: 15.1_

- [~] 7.3 Implement login/logout/refresh endpoints with 15-minute access JWT, 7-day httpOnly refresh cookie, and Redis-backed token denylist on logout
  _Requirements: 15.2, 15.3_

- [~] 7.4 Implement rate limiting on `/auth/login` and `/auth/register`: block after 5 consecutive failures within a 10-minute window using Redis counters
  _Requirements: 15.3_

- [~] 7.5 Implement per-request authorization middleware that enforces row-level tenant isolation for all user-owned resources (theses, analyses, monitoring)
  _Requirements: 15.4, 17.7_

- [~] 7.6 Implement `DELETE /users/me` account deletion: soft-delete user, purge PII from `users` row, anonymize related records
  _Requirements: 15.5_

- [~] 7.7 Implement `GET /users/me/export` endpoint returning all user data as a JSON archive
  _Requirements: 15.5_

- [~] 7.8 Implement role-based authorization guard for Admin-only endpoints (user management, system health, usage stats)
  _Requirements: 15.6, 17.7_

- [~] 7.9 Implement subscription plan enforcement middleware: check `subscriptions` table on each research/debate/monitoring request and return 429 with upgrade message when plan limit is reached
  _Requirements: 16.1, 16.2, 16.3_

- [~] 7.10 Implement usage counter increment in `billing/usage_tracker.py` for research analyses, debate runs, and monitoring slots; write per-user counters to `subscriptions` or a usage ledger table
  _Requirements: 16.3_

- [~] 7.11 Implement subscription downgrade on payment failure: set plan to Free, enforce Free limits, write notification, do not delete research data
  _Requirements: 16.4_

- [~] 7.12 Configure OpenTelemetry tracing and structured logging in FastAPI and Celery: emit request IDs, latencies, error codes, and agent execution times
  _Requirements: 18.1_

- [~] 7.13 Configure Sentry (or equivalent) error reporting in both the API and Celery worker processes
  _Requirements: 18.2_

- [~] 7.14 Implement TLS enforcement: configure the reverse proxy (nginx or cloud load balancer) to redirect HTTP to HTTPS and enforce TLS 1.2+
  _Requirements: 17.1_

- [~] 7.15 Build authentication pages in Next.js: `/register` and `/login` with form validation, error display, and redirect on success; store access token in memory, refresh token via httpOnly cookie
  _Requirements: 15.1, 15.2_

- [~] 7.16 Build Settings page (`/settings`) with account info, subscription plan display, notification preferences, and account deletion flow
  _Requirements: 15.5, 16.2_

- [~] 7.17 Write security tests: SQL injection attempts on search and filter params, JWT tampering, cross-user data access attempts, and prompt injection strings in search fields
  _Requirements: 17.2, 17.4, 17.7_

- [~] 7.18 Write load tests (Locust or k6) for the company search, financial data, and research creation endpoints under sustained concurrent load
  _Requirements: 18.1_

- [~] 7.19 Produce deployment runbook documenting: Docker Compose production setup, environment variable checklist, database backup schedule, and rollback procedure
  _Requirements: 18.4_

- [~] 7.20 Write end-to-end Playwright tests covering: registration → company search → financial review → start research → view debate → create thesis → monitoring setup
  _Requirements: 15.1, 2.1, 3.1, 8.1, 12.1, 13.1_

---

## Task Dependency Graph

```json
{
  "waves": [
    { "id": 0, "tasks": ["1.1", "1.2"] },
    { "id": 1, "tasks": ["1.3", "1.4"] },
    { "id": 2, "tasks": ["1.5"] },
    { "id": 3, "tasks": ["1.6", "1.9"] },
    { "id": 4, "tasks": ["1.7", "1.8", "1.10", "1.11", "1.12"] },
    { "id": 5, "tasks": ["1.13", "1.14", "1.15"] },
    { "id": 6, "tasks": ["2.1", "2.2", "2.3", "2.4", "2.5", "2.6", "2.7", "2.9"] },
    { "id": 7, "tasks": ["2.8", "2.10", "2.11", "2.12", "2.13"] },
    { "id": 8, "tasks": ["2.14"] },
    { "id": 9, "tasks": ["3.1"] },
    { "id": 10, "tasks": ["3.2", "3.3", "3.4"] },
    { "id": 11, "tasks": ["3.5", "3.6", "3.7"] },
    { "id": 12, "tasks": ["3.8", "3.9", "3.10"] },
    { "id": 13, "tasks": ["3.11", "3.12", "3.13", "3.14", "3.15", "3.17"] },
    { "id": 14, "tasks": ["3.16"] },
    { "id": 15, "tasks": ["3.18", "3.19", "3.20"] },
    { "id": 16, "tasks": ["4.1"] },
    { "id": 17, "tasks": ["4.2", "4.3", "4.4", "4.5", "4.6"] },
    { "id": 18, "tasks": ["4.7", "4.8", "4.9"] },
    { "id": 19, "tasks": ["4.10"] },
    { "id": 20, "tasks": ["5.1"] },
    { "id": 21, "tasks": ["5.2", "5.3", "5.4", "5.5", "5.6", "5.7"] },
    { "id": 22, "tasks": ["5.8", "5.9"] },
    { "id": 23, "tasks": ["5.10"] },
    { "id": 24, "tasks": ["6.1"] },
    { "id": 25, "tasks": ["6.2", "6.3", "6.4", "6.5", "6.6", "6.7"] },
    { "id": 26, "tasks": ["6.8"] },
    { "id": 27, "tasks": ["6.9", "6.10"] },
    { "id": 28, "tasks": ["7.1"] },
    { "id": 29, "tasks": ["7.2", "7.3", "7.4", "7.5", "7.6", "7.7", "7.8"] },
    { "id": 30, "tasks": ["7.9", "7.10", "7.11", "7.12", "7.13", "7.14"] },
    { "id": 31, "tasks": ["7.15", "7.16"] },
    { "id": 32, "tasks": ["7.17", "7.18", "7.19", "7.20"] }
  ]
}
```

## Notes

- Tasks marked with `- [ ]` in the original blueprint are optional but recommended for production readiness.
- Property-based tests (Tasks 1.14, 3.18, 3.19, 6.9) use `pytest-hypothesis` and correspond one-to-one with the seven Correctness Properties in `design.md`.
- Each phase ends with integration tests before the next phase begins to prevent regressions.
- The Claude API key and all other secrets must be set via environment variables before running any AI pipeline task.
- SEC EDGAR access requires a compliant User-Agent header identifying the application and contact email (configure in `backend/config.py`).
