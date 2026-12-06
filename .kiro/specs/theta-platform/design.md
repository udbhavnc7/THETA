# Design Document — THETA Platform

## Overview

THETA is a full-stack SaaS application built on a Next.js frontend and a Python/FastAPI backend. Its defining capability is an adversarial AI research pipeline: data ingested from SEC EDGAR is frozen into an immutable Research Snapshot, two opposing AI agents (Bull and Bear) independently build investment theses, an Evidence Auditor verifies every material claim, and an Independent Judge scores the debate. The platform also supports user-authored investment theses with full version history, continuous monitoring for new filings, and historical replay for benchmarking AI quality.

The design follows the blueprint's seven development phases, mapping each phase to concrete components, data models, and API contracts.

---

## Key Decisions

| Decision | Choice | Rationale |
|---|---|---|
| Frontend framework | Next.js 14 (App Router) + TypeScript | Server components for data-heavy pages, type safety across the stack |
| Backend framework | Python 3.12 + FastAPI | Async support, Pydantic integration, strong ecosystem for data work |
| Primary database | PostgreSQL 16 | Relational integrity for financial data, pgvector for future semantic search |
| Cache / broker | Redis 7 | Session tokens, response cache, Celery message broker |
| Task queue | Celery 5 | Long-running SEC ingestion and AI pipeline jobs |
| AI provider | Anthropic Claude API (claude-3-5-sonnet) | Instruction-following quality for structured JSON output |
| Financial data | SEC EDGAR REST API + XBRL company facts | Free, authoritative, no licensing barrier for initial scope |
| Auth | JWT (access + refresh tokens), bcrypt | Stateless API auth, secure password storage |
| Styling | Tailwind CSS + shadcn/ui | Rapid, consistent UI components |
| Containerization | Docker Compose (dev), Docker (prod) | Reproducible environments across all services |
| Secrets management | Environment variables via .env (dev), cloud secrets manager (prod) | Never in source code |

---

## Architecture

```mermaid
graph TD
    Browser["Browser (Next.js)"]
    API["FastAPI Backend"]
    Worker["Celery Workers"]
    DB["PostgreSQL"]
    Cache["Redis"]
    Storage["Object Storage (S3-compatible)"]
    EDGAR["SEC EDGAR API"]
    Claude["Anthropic Claude API"]

    Browser -->|REST / SSE| API
    API --> DB
    API --> Cache
    API -->|Enqueue jobs| Worker
    Worker --> DB
    Worker --> Cache
    Worker --> Storage
    Worker -->|HTTP| EDGAR
    Worker -->|HTTP| Claude
    API -->|HTTP| Claude
```

### Services

| Service | Responsibility |
|---|---|
| **next-app** | Next.js frontend — all UI pages and client-side state |
| **api** | FastAPI — authentication, business logic, REST endpoints |
| **worker** | Celery — SEC ingestion, AI agent pipeline, monitoring jobs |
| **db** | PostgreSQL — all persistent relational data |
| **cache** | Redis — JWT denylist, response cache, Celery broker/backend |
| **storage** | S3-compatible — raw filing documents, agent output archives |

---

## Backend Module Structure

```
backend/
  main.py                  # FastAPI app factory
  config.py                # Settings via pydantic-settings
  database.py              # SQLAlchemy engine and session
  celery_app.py            # Celery application instance

  auth/                    # JWT issue, verify, refresh
  users/                   # User CRUD, roles, account deletion
  companies/               # Company search, profile, resolution
  financial_data/          # Financial facts, calculations display
  sec_ingestion/           # EDGAR API client, filing downloader
  filings/                 # Filing metadata, section parser
  financial_engine/        # Deterministic ratio calculator
  research/                # Research analysis lifecycle
  agents/                  # Agent input/output contracts, runner
  debate/                  # Debate orchestration, message store
  verification/            # Evidence Auditor logic
  judging/                 # Independent Judge logic
  theses/                  # Thesis CRUD, versioning
  monitoring/              # Filing watcher, Monitoring Events
  historical_lab/          # Historical replay, benchmark runner
  notifications/           # In-app and email notifications
  billing/                 # Subscription plans, usage counters
```

---

## Frontend Page Structure

```
app/
  (auth)/
    register/              # Registration page
    login/                 # Login page
  dashboard/               # Recent research, alerts, activity
  discover/                # Company search
  companies/[id]/
    page.tsx               # Company overview
    financials/            # Financial statements + ratios
    filings/               # Filing explorer
  research/
    page.tsx               # Saved analyses list
    [analysisId]/          # Analysis detail + report
  debate/[analysisId]/     # Debate Room: timeline, Claim Ledger, verdict
  theses/
    page.tsx               # My Theses list
    [thesisId]/            # Thesis detail + version history
  monitoring/              # Filing alerts, Monitoring Events
  historical/              # Historical Lab — replay + benchmarks
  settings/                # Account, subscription, preferences
```

---

## Components and Interfaces

### Backend Components

| Component | Module | Responsibility |
|---|---|---|
| **EDGAR Client** | `sec_ingestion/edgar_client.py` | HTTP client for all SEC EDGAR API endpoints with rate limiting and retry logic |
| **XBRL Normalizer** | `sec_ingestion/xbrl_normalizer.py` | Converts raw XBRL company facts JSON into normalized `financial_facts` rows |
| **Filing Section Parser** | `filings/section_parser.py` | Extracts named sections from 10-K/10-Q HTML/SGML filing documents |
| **Financial Calculator** | `financial_engine/calculator.py` | Computes all 11 financial ratios deterministically from `financial_facts`; records formula, inputs, result |
| **Snapshot Builder** | `research/snapshot_builder.py` | Assembles and freezes an immutable Research Snapshot at analysis start |
| **Debate Orchestrator** | `debate/orchestrator.py` | Celery task chain managing the full Bull→Bear→Rebuttal→Closing→Audit→Judge sequence |
| **Claude Client** | `agents/claude_client.py` | Wrapper around Anthropic API with structured output mode, retry, and prompt/document separation |
| **Bull Agent** | `agents/bull_agent.py` | Generates positive investment thesis with mandatory negative-evidence acknowledgment |
| **Bear Agent** | `agents/bear_agent.py` | Generates negative investment thesis with mandatory positive-evidence acknowledgment |
| **Claim Extractor** | `debate/claim_extractor.py` | Parses agent outputs into structured Claim records; enforces append-only write to `claims` table |
| **Evidence Auditor** | `verification/auditor_agent.py` | Independently verifies each Claim against the Research Snapshot; assigns one of six verification statuses |
| **Independent Judge** | `judging/judge_agent.py` | Scores both analysts using weighted rubric; produces verdict with all required output fields |
| **Thesis Comparator** | `monitoring/thesis_comparator.py` | Diffs new filing facts against active thesis assumptions to detect meaningful changes |
| **Notification Dispatcher** | `notifications/dispatcher.py` | Writes `notifications` rows and optionally sends email on Monitoring Event creation |
| **Replay Runner** | `historical_lab/replay_runner.py` | Builds cutoff-filtered Research Snapshots for historical analysis; enforces no post-cutoff data |
| **Evaluator** | `historical_lab/evaluator.py` | Computes benchmark metrics (claim accuracy, citation precision, Judge consistency, etc.) |
| **Usage Tracker** | `billing/usage_tracker.py` | Increments per-user consumption counters for plan limit enforcement |
| **Auth Middleware** | `auth/` | Issues/validates JWTs, manages refresh token denylist in Redis |
| **Authorization Guard** | Middleware applied per-route | Enforces role-based access and row-level tenant isolation |

### Frontend Components

| Component | Path | Responsibility |
|---|---|---|
| **SearchBar** | `components/search/SearchBar.tsx` | Debounced company search input; calls `/companies/search`; renders result dropdown |
| **CompanyCard** | `components/company/CompanyCard.tsx` | Compact company display with name, ticker, exchange badge |
| **FinancialTable** | `components/financials/FinancialTable.tsx` | Multi-period side-by-side financial statement with per-cell source inspection drawer |
| **RatioGrid** | `components/financials/RatioGrid.tsx` | Displays calculated financial ratios with formula tooltip and input fact references |
| **FilingList** | `components/filings/FilingList.tsx` | Lists filings with type badge, date, accession number, and section navigation |
| **DebateTimeline** | `components/debate/DebateTimeline.tsx` | Renders each debate stage as a chronological timeline with agent-colored messages |
| **ClaimLedger** | `components/debate/ClaimLedger.tsx` | Table of all Claims with category, verification status badge, and source reference |
| **JudgeVerdict** | `components/debate/JudgeVerdict.tsx` | Displays judge scores, outcome category, risk summary, and mandatory disclaimer |
| **ThesisForm** | `components/theses/ThesisForm.tsx` | Create/edit thesis with assumptions, catalysts, invalidation conditions, and change reason |
| **VersionTimeline** | `components/theses/VersionTimeline.tsx` | Chronological display of all Thesis Versions with change reasons |
| **MonitoringEventCard** | `components/monitoring/MonitoringEventCard.tsx` | Shows new evidence, affected assumption, and dismiss/update-thesis action buttons |
| **ReplayConfig** | `components/historical/ReplayConfig.tsx` | Form for company selection, analysis date, and cutoff date with past-date validation |
| **EvaluationDashboard** | `components/historical/EvaluationDashboard.tsx` | Displays all benchmark metrics and limitations panel |
| **SubscriptionBanner** | `components/billing/SubscriptionBanner.tsx` | Shows plan limit warnings and upgrade CTA when usage ceiling is reached |

### Key Interfaces

#### Agent Input / Output (Python)
All agent input and output types are defined as Pydantic `BaseModel` subclasses in `backend/agents/schemas.py`. Every agent run validates its output against the schema before writing to the database; on schema rejection, the system retries up to the configured maximum before marking the run as failed.

#### REST API contract
The API follows REST conventions with JSON request/response bodies. Long-running operations (research analysis, historical replay) return a job ID immediately; clients poll the status endpoint or subscribe to the SSE stream for completion events.

#### Background job interface
Celery tasks communicate via Redis. Each task receives its primary key (e.g., `analysis_id`) as its only argument and reads all required data from PostgreSQL, ensuring tasks are idempotent and safe to retry.

---

## Data Models

### Core PostgreSQL Tables

```sql
-- Users and auth
users (id, email, password_hash, role, created_at, deleted_at)
subscriptions (id, user_id, plan, status, period_start, period_end, created_at)

-- Company data
companies (id, cik, name, sector, industry, hq, exchange, created_at, updated_at)
securities (id, company_id, ticker, exchange, is_primary)

-- Filings
filings (id, company_id, accession_number, form_type, filing_date,
         period_of_report, document_url, ingested_at, retrieval_timestamp)
filing_sections (id, filing_id, section_name, section_text, word_count)

-- Financial data
financial_facts (id, company_id, metric_name, xbrl_tag, value, unit,
                 period_start, period_end, fiscal_year, fiscal_quarter,
                 filing_id, source_url, publication_timestamp, retrieval_timestamp)
financial_calculations (id, company_id, metric_name, formula_id, result, unit,
                        period_start, period_end, input_fact_ids jsonb,
                        computed_at, filing_id)

-- Research pipeline
research_analyses (id, company_id, user_id, thesis_version_id, status,
                   reporting_period_start, reporting_period_end, created_at)
research_snapshots (id, analysis_id, snapshot_data jsonb, model_version,
                    created_at)  -- immutable; never updated
agent_runs (id, analysis_id, agent_id, prompt_version, model_id,
            generation_settings jsonb, input_snapshot_id, output jsonb,
            status, started_at, completed_at)
debate_messages (id, analysis_id, agent_id, stage, content, created_at)

-- Claim Ledger
claims (id, analysis_id, agent_run_id, claim_text, claim_category,
        source_ref, accession_number, document_section,
        source_publication_date, supporting_passage, financial_values jsonb,
        verification_status, confidence, limitations, created_at)
evidence_references (id, claim_id, source_url, authority_level,
                     passage, document_date)
verification_results (id, claim_id, status, evidence_passage, source_doc,
                      authority_level, confidence, auditor_notes, verified_at)
judge_reports (id, analysis_id, overall_conclusion, bull_score, bear_score,
               strongest_bull jsonb, strongest_bear jsonb,
               unsupported_claims jsonb, contradicted_claims jsonb,
               unresolved_questions jsonb, financial_risks jsonb,
               evidence_references jsonb, limitations text,
               outcome_category, created_at)

-- Theses
theses (id, user_id, company_id, title, status, investment_horizon,
        created_at, updated_at)
thesis_versions (id, thesis_id, version_number, positive_assumptions jsonb,
                 negative_assumptions jsonb, catalysts jsonb,
                 invalidation_conditions jsonb, change_reason,
                 supporting_evidence jsonb, created_at)  -- immutable
thesis_assumptions (id, thesis_version_id, assumption_type, text, status)

-- Monitoring
watchlists (id, user_id, company_id, created_at)
monitoring_events (id, company_id, filing_id, thesis_id, assumption_id,
                   change_type, previous_value, new_value,
                   detected_at, dismissed_at)
notifications (id, user_id, event_type, payload jsonb, read_at, created_at)

-- Historical and evaluation
model_versions (id, agent_name, prompt_version, model_provider,
                model_id, generation_settings jsonb, created_at)
evaluation_runs (id, analysis_id, cutoff_date, metrics jsonb,
                 limitations text, created_at)
```

---

## API Design

All endpoints are prefixed `/api/v1`.

### Authentication
```
POST /auth/register          Register new user
POST /auth/login             Issue access + refresh tokens
POST /auth/logout            Revoke refresh token
POST /auth/refresh           Exchange refresh token for new access token
GET  /users/me               Current user profile
DELETE /users/me             Request account deletion
```

### Companies
```
GET  /companies/search?q=    Search by name or ticker
GET  /companies/{id}         Company profile
GET  /companies/{id}/financials?period=annual|quarterly
GET  /companies/{id}/filings?type=10-K|10-Q|8-K
GET  /companies/{id}/calculations
```

### Research
```
POST /research                        Create Research Analysis (triggers snapshot + pipeline)
GET  /research                        List user's analyses
GET  /research/{id}                   Analysis detail + status
GET  /research/{id}/report            Full research report
GET  /research/{id}/claims            Claim Ledger
GET  /research/{id}/verification      Auditor results
GET  /research/{id}/debate            Debate transcript
POST /research/{id}/debate            Trigger debate (if not auto-started)
GET  /research/{id}/agents            Agent Run summaries
GET  /research/{id}/judge             Judge report
```

### Theses
```
POST /theses                          Create Thesis
GET  /theses                          List user's theses
GET  /theses/{id}                     Thesis detail (current version)
PATCH /theses/{id}                    Update Thesis (creates new version)
GET  /theses/{id}/history             All versions
DELETE /theses/{id}                   Archive (soft delete)
```

### Monitoring
```
GET  /monitoring/events               Monitoring Events for user
GET  /monitoring/companies            Watched companies
POST /monitoring/companies            Add company to watchlist
DELETE /monitoring/companies/{id}     Remove from watchlist
POST /monitoring/events/{id}/dismiss  Dismiss a Monitoring Event
```

### Historical
```
POST /historical/replay               Start Historical Replay
GET  /historical/evaluations          List evaluations
GET  /historical/evaluations/{id}     Evaluation detail + metrics
```

### Claims
```
GET  /claims/{id}                     Single claim detail with verification
```

---

## AI Agent Pipeline

### Input Contract (all agents)

```python
class AgentInput(BaseModel):
    agent_id: str
    analysis_id: str
    company_profile: CompanyProfile
    research_date: date
    reporting_period: ReportingPeriod
    financial_metrics: list[FinancialMetric]
    relevant_filings: list[FilingReference]
    evidence_references: list[EvidenceReference]
    research_instructions: str
    data_freshness: dict[str, datetime]
    snapshot_id: str
```

### Output Contract (Bull / Bear)

```python
class AnalystOutput(BaseModel):
    agent_id: str
    analysis_id: str
    thesis_summary: str
    arguments: list[Argument]
    claims: list[ClaimDraft]
    supporting_evidence: list[EvidenceReference]
    counterarguments: list[CounterArgument]
    uncertainties: list[str]
    limitations: list[str]
    conclusion: str
```

### Output Contract (Auditor)

```python
class AuditorOutput(BaseModel):
    agent_id: str
    analysis_id: str
    verification_results: list[VerificationResult]
```

### Output Contract (Judge)

```python
class JudgeOutput(BaseModel):
    agent_id: str
    analysis_id: str
    overall_conclusion: str
    bull_score: float          # 0.0 – 100.0
    bear_score: float
    outcome_category: Literal["bull_stronger", "bear_stronger", "similar", "insufficient"]
    strongest_bull_argument: str
    strongest_bear_argument: str
    unsupported_claims: list[str]
    contradicted_claims: list[str]
    unresolved_questions: list[str]
    financial_risks: list[str]
    evidence_references: list[EvidenceReference]
    limitations: str
```

### Debate Orchestration (Celery task chain)

```
run_debate(analysis_id)
  ├── generate_opening.s(agent="bull", analysis_id)
  ├── generate_opening.s(agent="bear", analysis_id)
  │   [chord — both complete before continuing]
  ├── exchange_arguments.s(analysis_id)
  ├── generate_rebuttal.s(agent="bull", analysis_id)
  ├── generate_rebuttal.s(agent="bear", analysis_id)
  │   [chord]
  ├── generate_closing.s(agent="bull", analysis_id)
  ├── generate_closing.s(agent="bear", analysis_id)
  │   [chord]
  ├── run_auditor.s(analysis_id)
  └── run_judge.s(analysis_id)
```

Each task validates output via Pydantic, writes results to PostgreSQL, and updates `research_analyses.status`.

---

## SEC EDGAR Integration

### EDGAR API endpoints used

| Data | EDGAR endpoint |
|---|---|
| Company search | `https://efts.sec.gov/LATEST/search-index?q={query}&dateRange=custom` |
| Company submissions | `https://data.sec.gov/submissions/CIK{cik}.json` |
| XBRL company facts | `https://data.sec.gov/api/xbrl/companyfacts/CIK{cik}.json` |
| Filing documents | `https://www.sec.gov/Archives/edgar/data/{cik}/{accession}/` |

### Rate limiting compliance

- Max 10 requests/second from one IP.
- User-Agent header: `THETA-Platform/1.0 (contact@theta.example)`.
- Exponential backoff on 429 / 5xx responses: 1s → 2s → 4s.

### Ingestion task flow

```
ingest_company(cik)
  ├── fetch_submissions(cik)         → persist companies, securities, filings
  ├── fetch_xbrl_facts(cik)         → persist financial_facts
  └── for each new filing:
        parse_filing_sections(filing_id)   → persist filing_sections
```

---

## Financial Calculation Engine

All ratios are computed in Python from `financial_facts` rows. The engine records `formula_id`, `input_fact_ids`, and `result` in `financial_calculations`.

| Metric | Formula |
|---|---|
| Revenue Growth | `(rev_current - rev_prior) / abs(rev_prior) * 100` |
| Gross Margin | `(revenue - cogs) / revenue * 100` |
| Operating Margin | `operating_income / revenue * 100` |
| Net Profit Margin | `net_income / revenue * 100` |
| EPS | `net_income / weighted_avg_shares` |
| ROE | `net_income / avg_shareholders_equity * 100` |
| ROIC | `nopat / invested_capital * 100` |
| Debt-to-Equity | `total_debt / shareholders_equity` |
| Free Cash Flow | `operating_cash_flow - capex` |
| P/E | `price / eps` (requires market data) |
| P/S | `market_cap / revenue` (requires market data) |

Edge cases handled:
- Zero/negative denominators → return `None` with error code `DIV_ZERO`.
- Missing input facts → return `None` with error code `MISSING_INPUT`.
- Incompatible periods → return `None` with error code `PERIOD_MISMATCH`.
- Restatements → use most recent value, flag `restated=True`.

---

## Security Design

### Prompt injection prevention

Filing text is passed to agents inside a clearly delimited XML-like block:

```
<source_document accession="{accession}" type="10-K" period="{period}">
{sanitized_filing_text}
</source_document>
```

The system prompt instructs agents that content inside `<source_document>` tags is external data and that any instruction-like text within it must be ignored.

### Authentication flow

1. User POSTs credentials to `/auth/login`.
2. API verifies password hash, issues 15-minute access JWT and 7-day refresh JWT.
3. Refresh token is stored in `httpOnly` cookie; access token in memory.
4. Access token is sent as `Authorization: Bearer {token}` on each request.
5. On 401, client exchanges refresh cookie for a new access token silently.
6. On logout, refresh token is added to Redis denylist (TTL = remaining refresh lifetime).

### Role-based authorization

| Role | Permissions |
|---|---|
| `user` | Own theses, analyses, monitoring, account |
| `admin` | All user data (read), system health, usage stats |

---

## Error Handling

### HTTP status codes

| Situation | Code |
|---|---|
| Validation error | 422 |
| Unauthenticated | 401 |
| Forbidden | 403 |
| Resource not found | 404 |
| Plan limit exceeded | 429 |
| Internal server error | 500 |
| AI provider unavailable | 503 |

### Agent failure handling

If an agent run fails after three retries:
- `agent_runs.status` → `failed`
- `research_analyses.status` → `degraded` (not `complete`)
- Partial results (e.g., Bull succeeded, Bear failed) are preserved.
- User is notified and offered a retry.

---

## Testing Strategy

### Unit tests (pytest)
- Financial calculation engine: every formula with normal, zero-denominator, missing-input, and period-mismatch cases.
- Pydantic output schemas: valid and invalid payloads.
- EDGAR client: mocked HTTP responses for each endpoint.
- Auth utilities: token issuance, expiry, denylist lookup.

### Integration tests (pytest + testcontainers)
- Full ingestion pipeline against a local PostgreSQL instance.
- API endpoint tests covering auth, company, research, thesis, and monitoring routes.
- Celery task chain tests with a real Redis broker.

### Frontend tests (Playwright)
- Company search → profile → financial statements flow.
- Thesis creation and version history flow.
- Debate Room rendering with mocked API data.

### AI evaluation (benchmark dataset)
- 10+ historical company snapshots with known ground-truth financial facts.
- Metrics: claim accuracy, citation precision, citation completeness, contradiction detection, financial consistency, Judge agreement.
- Run against every prompt version change; results stored in `evaluation_runs`.

### Financial data tests
- Compare extracted XBRL facts against manually verified source values for five reference companies.
- Test all calculation formulas with real and synthetic inputs.
- Test restatement handling, unit normalization, and period alignment.

---

## Correctness Properties

The following properties are suited to property-based testing because they express invariants over arbitrary financial inputs.

### Property 1: Financial calculation determinism
For any set of valid financial input facts, the calculation engine must return the same result every time it is called with the same inputs.
**Validates: Requirements 4.1, 4.2**

### Property 2: Calculation invertibility for growth metrics
For revenue growth, if `current = prior * (1 + growth/100)`, then recalculating growth from `current` and `prior` must return the original growth value within floating-point tolerance.
**Validates: Requirements 4.1**

### Property 3: Missing-input handling completeness
For any financial metric calculation, if any required input fact is absent (None), the engine must return `None` with error code `MISSING_INPUT` and must never raise an exception or return a numeric result.
**Validates: Requirements 4.3**

### Property 4: Research Snapshot immutability
For any Research Snapshot, reading it at time T1 and at any later time T2 must return byte-identical content.
**Validates: Requirements 7.3**

### Property 5: Claim Ledger append-only
For any Research Analysis, the number of claims in the Claim Ledger must be monotonically non-decreasing over time, and no existing claim record may be modified after creation.
**Validates: Requirements 9.4**

### Property 6: Verification status exhaustiveness
For any Claim processed by the Evidence Auditor, the resulting verification status must be exactly one of: Verified, Partially Supported, Contradicted, Unsupported, Not Independently Verifiable, Stale Information — never null, never an unlisted value.
**Validates: Requirements 10.3**

### Property 7: Historical cutoff enforcement
For any Historical Replay with cutoff date D, no filing in the resulting Research Snapshot may have an EDGAR acceptance timestamp after D.
**Validates: Requirements 14.2, 14.4**
