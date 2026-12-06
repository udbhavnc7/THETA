

## Phase 4 — Thesis Management

- [x] 4.1 Write and apply Alembic migrations for Phase 4 tables: 	heses, 	hesis_versions, 	hesis_assumptions
  _Requirements: 12.1, 12.3_

- [~] 4.2 Implement POST /api/v1/theses endpoint: create thesis and first 	hesis_versions record (immutable) with all required fields; link to company and user
  _Requirements: 12.1, 12.2_

- [~] 4.3 Implement PATCH /api/v1/theses/{id} endpoint: create new 	hesis_versions record storing previous version, updated content, timestamp, and change reason; never modify existing version rows
  _Requirements: 12.3_

- [~] 4.4 Implement GET /api/v1/theses/{id}/history endpoint returning all versions in chronological order with per-version change reason and timestamp
  _Requirements: 12.4_

- [~] 4.5 Implement thesis-analysis association: allow POST /api/v1/research to accept optional 	hesis_version_id, linking the resulting analysis to that thesis snapshot
  _Requirements: 12.5_

- [~] 4.6 Implement thesis status state machine in ackend/theses/status.py enforcing valid transitions between: Draft → Under Review → Active → Strengthened/Weakened → Invalidated/Archived
  _Requirements: 12.2_

- [x] 4.7 Build My Theses page (/theses) with list grouped by status and links to create a new thesis from company page and from research results page
  _Requirements: 12.7_

- [x] 4.8 Build Thesis Detail page (/theses/[id]) showing current assumptions, catalysts, invalidation conditions, status badge, and version history timeline
  _Requirements: 12.3, 12.4_

- [~] 4.9 Build Thesis Create/Edit form with fields for positive/negative assumptions, investment horizon, catalysts, and invalidation conditions; require change reason on edit
  _Requirements: 12.1, 12.3_

- [~] 4.10 Write integration tests for thesis CRUD: create, update (verify new version created, old version unchanged), history retrieval, and status transitions
  _Requirements: 12.3, 12.4, 12.6_

