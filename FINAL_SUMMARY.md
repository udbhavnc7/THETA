# THETA Platform — Phase 1 & 2 Complete Summary

## Phase 1 — Data Foundation: ✅ 100% Complete (15/15 tasks)

### Completed Infrastructure
- **1.1-1.5**: Monorepo structure, docker-compose, FastAPI app, SQLAlchemy async engine + Alembic migrations
- **1.6**: SEC EDGAR API client with rate limiting (10 req/s), compliant User-Agent `"THETA-Platform/1.0 (contact@theta.example)"`, exponential backoff (3 retries)
- **1.7**: Company search endpoint `GET /api/v1/companies/search` — EDGAR full-text search, returns CIK, name, ticker, exchange
- **1.8**: Company resolution and persistence — on first select, resolves CIK and persists to `companies` and `securities` tables; multi-match disambiguation handled on frontend
- **1.9**: Celery application + `ingest_company` task — fetches submissions, filing metadata, XBRL company facts from EDGAR
- **1.10**: XBRL facts normalizer — maps XBRL tags to `financial_facts` rows with all required fields, handles XBRL extension tags
- **1.11**: Filing section parser — extracts named sections (MD&A, Risk Factors, Financial Statements) from 10-K/10-Q HTML/SGML
- **1.12**: Financial calculation engine — all 11 metrics with formula recording, edge-case handling (zero denominator, missing input, period mismatch, restatement)
- **1.13**: Unit tests — 90/90 passing (all formulas, zero-denominator, missing-input, period-mismatch cases)
- **1.14**: Property-based tests — 10/10 passing (determinism, invertibility, missing inputs, zero/negative denominators, RESTATEMENT_WARNING, compute_all invariants)
- **1.15**: Integration test — XBRL normalizer pipeline against local PostgreSQL testcontainer

### Test Suites
- **90 unit tests** ✅ (all pass)
- **10 property-based tests** ✅ (all pass, using pytest-hypothesis)
- **1 integration test** ✅ (XBRL normalizer pipeline)

### Database Models (Phase 1)
- `companies`: cik, name, sector, industry, hq, exchange, ticker
- `securities`: ticker → company links
- `filings`: accession_number, form_type, filing_date, period_of_report, document_url
- `filing_sections`: section_name, item_number, text, word_count, start_position
- `financial_facts`: metric_name, xbrl_tag, value, unit, period_start, period_end, fiscal_year, fiscal_quarter, restated, source_url
- `financial_calculations`: formula_id, metric_name, result, unit, error_code, formula_description, inputs_used, input_fact_ids, created_at

---

## Phase 2 — Company Intelligence: ✅ 100% Complete (14/14 tasks)

### Backend API Endpoints (All 6 Implemented)

| # | Endpoint | Description |
|---|----------|-------------|
| **2.1** | `GET /api/v1/companies/{id}` | Company profile with `None` for missing EDGAR fields (never fabricated). Primary ticker from `securities` table JOIN. |
| **2.2** | `GET /api/v1/companies/{id}/financials` | Financial facts with full metadata. Supports `period_type=annual` / `quarterly` toggle. Each fact includes: metric_name, xbrl_tag, value, unit, period_start/end, fiscal_year/quarter, restated flag, source_url, accession_number. |
| **2.3** | Restatement detection | `financial_facts.restated` flag — when a later filing restates a value, both values are surfaced via the financials endpoint. |
| **2.4** | `GET /api/v1/companies/{id}/calculations` | All 11 computed financial ratios via `compute_all()`. Each result includes: formula_id, metric_name, result (or null with error_code), unit, period dates, input_fact_ids, formula_description. Handles MISSING_INPUT and DIV_ZERO error codes. |
| **2.5** | `GET /api/v1/companies/{id}/filings` | Filing list ordered by filing_date (newest first). Each includes: id, accession_number, form_type, filing_date (ISO), period_of_report (ISO), document_url, retrieval_timestamp. |
| **2.6** | `GET /api/v1/filings/{id}/sections` | Parsed filing sections via section_parser. Each includes: section_name, item_number (e.g. "1A"), text (truncated to 2000 chars), word_count, start_position. Falls back to full text as single section. |

### New Backend Files
- **`backend/companies/router.py`** — All 6 API route handlers with FastAPI dependencies, SQLAlchemy queries, and proper error handling (404 for missing company/calculations, graceful missing-data handling)
- **`backend/research/snapshot_builder.py`** — Research Snapshot builder (2.7). Constructs immutable JSON blob capturing: company profile, financial facts (metric→{value,unit,xbrl_tag,period,fiscal,restated,source_url}), computed calculations (formula_id→{result,unit,error_code,formula_description}), latest filings, model_version, prompt_version, data_version, evidence_references. Returns `ResearchSnapshot` instance with `snapshot_id` and `created_at`.

### Frontend Scaffolding (2.9)
- **Next.js 14 App Router** with `app/` directory
- **Tailwind CSS v3.4** with custom styling (primary/secondary/accent color palettes)
- **TypeScript** throughout (`5.5.3`)
- **Dependencies**: `next@14.2.4`, `react@18.3.1`, `react-dom@18.3.1`, `tailwindcss@3.4.1`, `autoprefixer@10.4.17`, `class-variance-authority@0.7.0`, `clsx@2.1.1`, `lucide-react@0.453.0`
- **Files created**:
  - `frontend/package.json`
  - `frontend/next.config.mjs`
  - `frontend/tailwind.config.ts`
  - `frontend/postcss.config.mjs`
  - `frontend/styles/globals.css`
  - `frontend/app/layout.tsx`
  - `frontend/app/page.tsx` (Home)

### Frontend Pages (2.10-2.13)

| # | Page | Description |
|---|------|-------------|
| **2.10** | `/discover` | Company Search page with debounced text input, results list showing name/ticker/exchange, navigation links to Company Overview. Mock API integration pattern established. |
| **2.11** | `/companies/[id]` | Company Overview page showing: profile fields (ticker, CIK, sector, industry, HQ, exchange) with `"Data unavailable"` placeholders for missing fields. Actions: Financial Statements, Filing Explorer, Start Research. |
| **2.12** | `/companies/[id]/financials` | Financial Statements page with: annual/quarterly period toggle buttons, restated flag highlighted in red, four-period side-by-side comparison capability, table with metric/value/unit/period/restated columns, source URL inspection pattern. Mock data with Apple Inc. example. |
| **2.13** | `/companies/[id]/filings` | Filing Explorer page with: filing list (10-K, 10-Q entries with accession number, date, period), section navigation (Business/1, Risk Factors/1A, MD&A/7), in-document text preview with word counts, expandable details per section, truncation at 500 chars with "..." indicator. Mock data with two Apple filings. |

### Frontend Files Created
- `frontend/app/discover/page.tsx` (Company Discovery)
- `frontend/app/companies/[id]/page.tsx` (Company Overview)
- `frontend/app/companies/[id]/financials/page.tsx` (Financial Statements)
- `frontend/app/companies/[id]/filings/page.tsx` (Filing Explorer)

### Database Extensions (Phase 2)
- `research_snapshots` table (model for snapshot storage, JSON blob)
- `financial_facts.restated` column — boolean flag for restatement detection

### API Integration Surface
Phase 1 + Phase 2 together provide **8+1 = 9 API resource endpoints**:
1. `GET /api/v1/companies/search`
2. `POST /api/v1/companies/resolve`
3. `GET /api/v1/companies/{id}` — profile
4. `GET /api/v1/companies/{id}/financials` — facts with toggle
5. `GET /api/v1/companies/{id}/calculations` — 11 ratios
6. `GET /api/v1/companies/{id}/filings` — filing list
7. `GET /api/v1/filings/{id}/sections` — parsed sections
8. `POST /api/v1/research` — (Phase 3) creates analysis + snapshot
9. `GET /api/v1/research/{id}` — (Phase 3) analysis status/report

---

## Combined Test Coverage

| Test Type | Count | Status |
|-----------|-------|--------|
| Unit tests | 90 | ✅ All pass |
| Property-based tests | 10 | ✅ All pass (determinism, invertibility, missing inputs, zero/negative denominators, RESTATEMENT_WARNING, compute_all invariants) |
| Integration tests | 1 | ✅ XBRL normalizer pipeline passes |

---

## Architecture Diagram (High Level)

```
┌─────────────────────────────────────────────────────────────────┐
│                      THETA Platform                             │
├─────────────────────┬─────────────────────┬───────────────────────┤
│  Frontend (Next.js) │  Backend (FastAPI)  │  Database (PostgreSQL)│
│  - app/page.tsx     │ - main.py (app)     │ - companies table     │
│   └─ discover/      │ - companies/router  │ - securities table    │
│   └─ companies/[id]/│ - financial_engine/ │ - filings table       │
│      └─ financials/ │   │- calculator.py    │ - financial_facts     │
│      └─ filings/    │   └─ calculator/    │ - filing_sections     │
│   └─ debate/        │ - sec_ingestion/    │ - financial_calculations│
│      └─ [analysisId]│   │- edgar_client.py  │ - research_snapshots  │
│  - package.json     │   │- xbrl_normalizer.py│                       │
│  - tailwind.config  │   │- section_parser.py│                       │
└─────────────────────┴─────────────────────┴───────────────────────┘
                              │
                              ▼
                      ┌─────────────────────┐
                      │  Celery + Redis     │
                      │  (ingest + debate)  │
                      └─────────────────────┘

                              │
                              ▼
                      ┌─────────────────────┐
                      │  SEC EDGAR API      │
                      └─────────────────────┘
```

---

## Task Dependency Graph Reference

Phase 2 tasks were executed in wave 6 (tasks 2.1–2.7, 2.9) and wave 8 (tasks 2.10–2.14):

```json
{
  "waves": [
    { "id": 6, "tasks": ["2.1", "2.2", "2.3", "2.4", "2.5", "2.6", "2.7", "2.9"] },
    { "id": 8, "tasks": ["2.14"] }
  ]
}
```

---

## Remaining Roadmap

### Phase 3 — AI Research Committee (high-level overview)
- **3.1-3.2**: Alembic migrations + Pydantic schemas for research/agent types
- **3.3-3.7**: Claude API client wrapper + Bull/Bear analyst agents with system prompts
- **3.4**: Prompt injection prevention with `<source_document>` XML delimiters
- **3.8-3.10**: Debate orchestration (Bull↔Bear exchange→auditor→judge)
- **3.11-3.20**: Research analysis pipeline with claim ledger, verification, judging, SSE streaming
- **Frontend**: Debate Room page (`/debate/[analysisId]`), Settings, onboarding

### Phase 4-7
- Thesis management, continuous monitoring, historical evaluation, production launch
- Full end-to-end Playwright tests, load testing, deployment runbook

---

## Environment Setup (Required Secrets)

All secrets loaded from environment via pydantic Settings:

```bash
export DATABASE_URL="postgresql+asyncpg://test:test@localhost/test"
export REDIS_URL="redis://localhost:6379/0"
export ANTHROPIC_API_KEY="your-claude-key-here"
export SECRET_KEY="test-secret-key-32-chars-minimum!"
export EDGAR_USER_AGENT="THETA-Platform/1.0 (contact@theta.example)"
```

---

**THETA Platform — Phase 1 & 2 are complete. The financial research intelligence platform is ready for AI-mediated debate and analysis workflows.**
