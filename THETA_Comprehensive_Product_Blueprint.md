# THETA --- Comprehensive Product Blueprint

**Product:** THETA\
**Category:** AI-powered Financial Research Intelligence Platform\
**Version:** 1.0\
**Document type:** Product Requirements Document (PRD), technical
architecture and development blueprint\
**Status:** Foundational specification

**Tagline:** Research that survives scrutiny.

------------------------------------------------------------------------

## 1. Executive Summary

THETA is an evidence-first financial research platform that helps users
investigate publicly traded companies, challenge investment assumptions,
evaluate competing financial arguments and monitor the evolution of
investment theses.

The platform combines financial data engineering, AI-powered research
agents, adversarial debate, evidence verification and historical
performance evaluation.

Its research committee consists of four specialised components:

-   **Bull Analyst:** Constructs the strongest evidence-backed positive
    investment thesis.
-   **Bear Analyst:** Constructs the strongest evidence-backed negative
    investment thesis.
-   **Evidence Auditor:** Independently verifies financial claims,
    calculations and citations.
-   **Independent Judge:** Evaluates both arguments and produces a
    reasoned assessment.

THETA goes beyond generating financial summaries. It creates an
auditable research process where claims can be traced to their sources,
assumptions can be challenged and previous conclusions can be revisited
when new information becomes available.

### 1.1 The problem

Financial research is fragmented across regulatory filings, financial
statements, earnings reports, market data, management commentary,
industry developments and analyst interpretations.

Individual investors and independent researchers often struggle to
combine these sources into a consistent research process. Generic AI
chatbots introduce another problem: they can produce convincing
explanations without accurately supporting every claim.

### 1.2 The solution

THETA provides a structured workflow:

1.  Collect company information from identifiable sources.
2.  Normalize financial data and calculate metrics deterministically.
3.  Have opposing AI analysts independently develop competing theses.
4.  Let both sides challenge each other's arguments.
5.  Independently verify important claims.
6.  Evaluate evidence and reasoning through an independent judge.
7.  Produce an auditable research report.
8.  Revisit the thesis when new information becomes available.

### 1.3 Product philosophy

**Evidence over confidence.**

THETA should not reward an agent merely for sounding convincing.
Conclusions should be evaluated using factual accuracy, evidence
quality, logical consistency and appropriate uncertainty.

### 1.4 What THETA is not

THETA is not intended to be a brokerage, automated trading bot, price
prediction engine, generic chatbot, guarantee of investment returns or
replacement for qualified financial professionals. Its primary purpose
is financial research and thesis validation.

------------------------------------------------------------------------

## 2. Vision, Mission and Objectives

### Vision

Become a trusted financial research intelligence platform where
investment assumptions are continuously challenged, tested and evaluated
against real financial evidence.

### Mission

Make rigorous financial research more accessible through structured
data, adversarial AI reasoning and transparent evidence verification.

### Product objectives

1.  Make company research accessible without requiring users to manually
    examine hundreds of pages of filings.
2.  Provide balanced opposing interpretations of financial information.
3.  Reduce unsupported financial claims through evidence verification.
4.  Maintain a historical record of research assumptions and
    conclusions.
5.  Evaluate AI research quality using measurable benchmarks.
6.  Build a scalable platform that can support multiple markets and
    financial instruments.

------------------------------------------------------------------------

## 3. Target Users and Initial Market

### Primary users

-   **Self-directed investors:** Independently research companies and
    challenge their own investment assumptions.
-   **Independent financial researchers:** Examine financial statements,
    industry developments and company fundamentals.
-   **Finance students and enthusiasts:** Learn how opposing investment
    arguments are constructed and evaluated.

### Secondary users

-   Independent equity analysts.
-   Financial research communities.
-   Investment research teams.
-   Academic finance researchers.
-   Financial educators.

### Initial target market

Start with self-directed investors and independent financial researchers
interested in US-listed companies. Avoid attempting to serve
institutional investment firms from the beginning; their data,
compliance, security and integration requirements are substantially more
demanding.

------------------------------------------------------------------------

## 4. Core Product Modules

THETA consists of seven major modules.

### Module 1: Company Intelligence

**Purpose:** Provide a consolidated research workspace for each company.

**Company search** - Search by company name or ticker. - Resolve ticker
and exchange. - Display company profile.

**Company overview** - Company description. - Sector and industry. -
Headquarters. - Exchange and ticker. - Market capitalization, where
licensed data is available. - Historical financial performance.

**Financial statements** - Income statement. - Balance sheet. - Cash
flow statement. - Quarterly and annual comparisons.

**Financial indicators** - Revenue growth. - Gross margin. - Operating
margin. - Net profit margin. - Earnings per share. - Return on equity. -
Return on invested capital. - Debt-to-equity. - Free cash flow. -
Price-to-earnings. - Price-to-sales. - Enterprise value multiples.

All financial ratios must be calculated using deterministic application
code. The formulas and input values should be inspectable.

**Filing explorer** - 10-K. - 10-Q. - 8-K. - 20-F. - Relevant amendments
and other supported filing types.

Users should be able to browse documents, search sections and inspect
original sources.

### Module 2: Investment Thesis Workspace

**Purpose:** Allow users to create, organize and monitor their own
investment research.

A thesis represents a user's current interpretation of a company's
prospects.

**Create a thesis** - Select company. - Enter thesis title. - Record
positive assumptions. - Record risks and negative assumptions. - Select
investment horizon. - Record expected catalysts. - Define conditions
that would invalidate the thesis.

**Example --- NVIDIA**

Positive assumptions: - Continued demand for AI computing. - Growth in
data-center revenue. - Strong competitive positioning.

Negative assumptions: - Customer concentration. - Potential margin
pressure. - Increasing competition.

**Thesis status** - Draft. - Under review. - Active. - Strengthened. -
Weakened. - Invalidated. - Archived.

**Thesis history**

Every important revision should store: - Previous version. - Updated
version. - Timestamp. - Reason for change. - Supporting evidence.

Users must be able to distinguish original assumptions from later
revisions.

### Module 3: Adversarial Debate Engine

**Purpose:** Generate competing investment interpretations using
specialised AI agents.

**Bull Analyst responsibilities** - Identify financial strengths. -
Examine revenue and earnings growth. - Identify competitive
advantages. - Investigate growth opportunities. - Examine management's
strategic direction. - Identify positive catalysts. - Defend the
positive investment thesis.

The Bull must acknowledge serious negative evidence instead of ignoring
it.

**Bear Analyst responsibilities** - Identify financial weaknesses. -
Investigate increasing debt. - Examine declining margins. - Identify
customer concentration. - Examine competitive threats. - Investigate
regulatory and operational risks. - Challenge optimistic assumptions. -
Defend the negative investment thesis.

The Bear must acknowledge positive financial evidence instead of
selectively ignoring it.

**Debate workflow** 1. Both agents receive the same research snapshot.
2. Each independently prepares an opening argument. 3. Each submits
structured claims and supporting evidence. 4. Each receives the opposing
argument. 5. Bull produces a rebuttal. 6. Bear produces a rebuttal. 7.
Both submit closing arguments. 8. Evidence Auditor examines the claims.
9. Judge evaluates the complete debate.

**Debate constraints** - Agents cannot invent financial figures. -
Important factual claims require citations. - Forecasts must be labelled
as forecasts. - Management statements must be distinguished from
independently verified facts. - Arguments must acknowledge material
uncertainty. - Agents cannot modify source documents or evidence
records.

The debate should be reproducible using a fixed research snapshot, model
version and prompt version.

### Module 4: Evidence and Verification Engine

**Purpose:** Independently examine the factual reliability of the
debate.

This is one of THETA's most important engineering components.

**Claim Ledger**

Every important statement is converted into a structured claim
containing: - Claim ID. - Agent ID. - Claim text. - Claim category. -
Referenced source. - Filing accession number, where applicable. -
Document section. - Source publication date. - Supporting passage. -
Relevant financial values. - Verification result. - Confidence and
limitations.

**Claim categories** 1. Reported financial fact. 2. Derived financial
calculation. 3. Management statement. 4. Historical observation. 5.
Forecast. 6. Analytical inference. 7. Opinion. 8. External contextual
claim.

**Verification statuses** - Verified. - Partially supported. -
Contradicted. - Unsupported. - Not independently verifiable. - Stale
information.

The Auditor must distinguish a lack of evidence from evidence that a
claim is false.

**Verification process** 1. Extract the claim. 2. Identify its type. 3.
Retrieve the relevant source. 4. Check document and reporting period. 5.
Compare numerical values. 6. Examine surrounding context. 7. Check for
contradictory information. 8. Produce a structured verification result.

**Source hierarchy** 1. Regulatory filings and official disclosures. 2.
Company-reported financial statements. 3. Official company
announcements. 4. Licensed financial data providers. 5. Credible
secondary publications. 6. Other contextual sources.

A source's authority must be recorded rather than assumed to make every
statement true.

### Module 5: Independent Judge

**Purpose:** Evaluate the Bull and Bear arguments without simply
choosing the more persuasive writing style.

**Initial evaluation framework**

  Criterion                    Initial weight
  -------------------------- ----------------
  Financial accuracy                      30%
  Evidence quality                        25%
  Logical reasoning                       20%
  Counterargument handling                15%
  Uncertainty recognition                 10%

These weights are starting hypotheses, not scientifically established
measures. They must be validated experimentally.

**Judge responsibilities** - Evaluate both agents independently. -
Examine the Auditor's findings. - Identify unsupported claims. -
Identify omitted material evidence. - Evaluate the strength of
rebuttals. - Identify logical contradictions. - Explain which arguments
were strongest. - Identify unresolved questions. - Produce an overall
assessment.

**Possible outcomes** - Bull has stronger evidence. - Bear has stronger
evidence. - Both arguments are similarly supported. - Evidence is
insufficient to determine a winner.

The Judge must not be forced to select a winner.

**Judge output** 1. Overall conclusion. 2. Bull score. 3. Bear score. 4.
Strongest Bull argument. 5. Strongest Bear argument. 6. Unsupported
claims. 7. Contradicted claims. 8. Important unresolved questions. 9.
Key financial risks. 10. Evidence references. 11. Research limitations.

The verdict assesses argument quality; it is not an instruction to buy,
sell or hold a security.

### Module 6: Thesis Monitoring

**Purpose:** Keep previously created research relevant as companies
release new information.

**Features** - Monitor newly published company filings. - Detect changes
in financial metrics. - Identify new management disclosures. - Detect
changes in previously stated risks. - Compare new information with saved
assumptions. - Identify strengthened or weakened claims. - Notify users
when important changes occur.

**Example**

Original thesis: "NVIDIA will maintain strong data-center revenue
growth."

When a new quarterly filing becomes available, THETA: 1. Retrieves the
filing. 2. Extracts relevant revenue figures. 3. Compares them with the
previous reporting period. 4. Identifies relevant management commentary.
5. Checks the original assumption. 6. Explains whether the new evidence
strengthens, weakens or leaves the thesis unchanged.

Monitoring must not automatically rewrite a user's original thesis.

### Module 7: Historical Debate and Evaluation

**Purpose:** Measure the reliability of THETA's research system.

This module is essential for making THETA a serious AI and financial
systems project.

**Historical replay**

Users select: - Company. - Historical analysis date. - Filing
availability cutoff. - Research methodology.

THETA retrieves only information publicly available by that cutoff and
recreates the research process.

**Evaluation capabilities** - Bull argument quality. - Bear argument
quality. - Financial claim accuracy. - Citation accuracy. - Judge
consistency. - Forecast calibration. - Missed risks. - Missed
opportunities.

**Historical evaluation safeguards**

Each research snapshot must record: - Source publication timestamp. -
Filing acceptance timestamp where available. - Retrieval timestamp. -
Data version. - Model version. - Prompt version.

A historical report must never silently incorporate information
published after its selected cutoff.

------------------------------------------------------------------------

## 5. Complete User Journeys

### Journey A: First-time company research

1.  User registers.
2.  User opens the dashboard.
3.  User searches for a company.
4.  THETA resolves the ticker.
5.  THETA displays the company profile.
6.  User opens Company Intelligence.
7.  User explores financial statements and filings.
8.  User starts a new research analysis.
9.  User selects the research period.
10. THETA creates a research snapshot.
11. Bull and Bear independently investigate the company.
12. Agents debate.
13. Auditor verifies claims.
14. Judge produces the final assessment.
15. User explores evidence and saves the report.

### Journey B: Creating an investment thesis

1.  User opens a company.
2.  Selects Create Thesis.
3.  Enters assumptions and expected catalysts.
4.  Records risks and invalidation conditions.
5.  Saves the thesis.
6.  Starts an adversarial review.
7.  Receives the research committee's assessment.
8.  Updates or retains the thesis.
9.  THETA stores version history.

### Journey C: Monitoring an existing thesis

1.  A new filing is detected.
2.  THETA retrieves and processes it.
3.  Relevant financial facts are extracted.
4.  New information is compared with saved assumptions.
5.  The platform identifies meaningful changes.
6.  User receives an alert.
7.  User opens the updated research.
8.  User can initiate another debate.

------------------------------------------------------------------------

## 6. Application Structure and Pages

### Main navigation

1.  **Dashboard:** Recent research, followed companies, active theses,
    alerts and research activity.
2.  **Discover:** Company search, supported research topics and company
    discovery.
3.  **Companies:** Company overview, financial statements, filing
    explorer, valuation and industry comparisons.
4.  **Research:** New analyses, saved reports, debate history and
    research methodology.
5.  **Debate Room:** Bull, Bear, live debate timeline, Claim Ledger,
    Auditor results and Judge's report.
6.  **My Theses:** Active, draft, strengthened, weakened and archived
    theses.
7.  **Monitoring:** Filing alerts, thesis updates and company
    developments.
8.  **Historical Lab:** Historical replay, benchmark results, agent
    performance and judge reliability.
9.  **Settings:** Account, subscription, notifications, research
    preferences, privacy and integrations.

------------------------------------------------------------------------

## 7. Technical Architecture

### 7.1 Recommended technology stack

  Layer              Technology
  ------------------ -------------------------------
  Frontend           Next.js, React, TypeScript
  Styling            Tailwind CSS
  Backend            Python, FastAPI
  AI provider        Claude API initially
  AI orchestration   Custom workflow orchestration
  Data ingestion     Python workers
  Financial data     SEC EDGAR, XBRL
  Market data        Licensed market-data provider
  Database           PostgreSQL
  Vector retrieval   pgvector when needed
  Cache              Redis
  Background jobs    Celery
  Object storage     S3-compatible storage
  Deployment         Docker, cloud hosting
  Monitoring         Sentry, OpenTelemetry

Streamlit can be used for early experiments, but the production product
should have a dedicated frontend.

### 7.2 High-level architecture

**Frontend** - Authentication. - Dashboard. - Company workspace. -
Research workspace. - Debate interface.

**Backend API** - User management. - Company services. - Research
management. - Thesis management. - Subscription management.

**Data services** - Company resolution. - SEC ingestion. - Filing
parser. - XBRL extraction. - Financial calculations. - Market data
integration.

**AI services** - Research context builder. - Bull agent. - Bear
agent. - Evidence Auditor. - Independent Judge. - Thesis monitoring
agent.

**Infrastructure** - PostgreSQL. - Redis. - Background workers. - Object
storage. - Logging and monitoring.

### 7.3 Recommended backend organization

``` text
backend/
  auth/
  users/
  companies/
  financial_data/
  sec_ingestion/
  filings/
  financial_engine/
  research/
  agents/
  debate/
  verification/
  judging/
  theses/
  monitoring/
  historical_lab/
  notifications/
  billing/
```

Avoid putting the entire system into one large backend file.

------------------------------------------------------------------------

## 8. Data Acquisition and Processing

### 8.1 SEC EDGAR

Initial primary data source.

Retrieve: - Company submissions. - Filing metadata. - 10-K documents. -
10-Q documents. - 8-K documents. - XBRL company facts. - Relevant
amendments.

Use the SEC's official data APIs and filing archives. Follow its
identification and fair-access requirements.

### 8.2 Data ingestion workflow

1.  User searches for a company.
2.  Resolve ticker to company identifier and CIK.
3.  Retrieve submission history.
4.  Identify relevant filings.
5.  Download supported documents.
6.  Parse filing sections.
7.  Extract structured financial facts.
8.  Normalize units and periods.
9.  Store document metadata.
10. Generate searchable evidence chunks.
11. Preserve source references.

### 8.3 Financial data normalization

Financial data must include: - Company identifier. - Metric name. -
Original taxonomy tag. - Value. - Unit. - Reporting period. - Fiscal
year. - Fiscal quarter. - Filing accession number. - Source document. -
Publication timestamp.

Do not assume identically named metrics from different companies are
always comparable. Company-specific XBRL extensions require special
handling.

### 8.4 Financial calculations

All financial calculations should happen in Python.

Examples:

**Revenue growth**

`(Current Revenue - Previous Revenue) / Previous Revenue × 100`

**Net profit margin**

`Net Income / Revenue × 100`

**Debt-to-equity**

`Total Debt / Shareholders' Equity`

**Free cash flow**

`Operating Cash Flow - Capital Expenditure`

The calculation engine should record formulas, source values, units and
reporting periods.

It must handle missing values, negative denominators, restatements and
incompatible reporting periods.

------------------------------------------------------------------------

## 9. AI Agent Specifications

### 9.1 Agent input contract

All research agents receive: - Company profile. - Research date. -
Selected reporting period. - Financial metrics. - Relevant filings. -
Evidence references. - Research instructions. - Data freshness
information.

### 9.2 Agent output contract

Every agent should return validated structured data.

Recommended fields: - `agent_id` - `analysis_id` - `thesis_summary` -
`arguments` - `claims` - `supporting_evidence` - `counterarguments` -
`uncertainties` - `limitations` - `conclusion`

Use Pydantic to validate outputs before accepting them.

### 9.3 Model independence

The system should not assume that four agents using the same model are
independent sources of truth.

Independence should come from: - Different objectives. - Different
research instructions. - Separate evidence retrieval. - Independent
claim generation. - Independent evaluation. - Deterministic factual
verification.

Experiment with different model providers later, comparing quality, cost
and latency.

### 9.4 Prompt versioning

Store: - Agent name. - Prompt version. - Model provider. - Model
identifier. - Generation settings. - Input snapshot. - Output. -
Timestamp.

This makes previous research reproducible and helps investigate
regressions.

------------------------------------------------------------------------

## 10. Database Design

Recommended initial PostgreSQL entities:

  Table                    Purpose
  ------------------------ ----------------------------------
  users                    Account information
  subscriptions            Plan and billing status
  companies                Company profiles
  securities               Tickers and exchange identifiers
  filings                  Filing metadata
  filing_sections          Parsed filing content
  financial_facts          Structured financial values
  financial_calculations   Derived metrics
  research_analyses        Research sessions
  research_snapshots       Immutable analysis inputs
  agent_runs               Individual agent executions
  debate_messages          Debate transcript
  claims                   Claim Ledger records
  evidence_references      Source passages and citations
  verification_results     Auditor findings
  judge_reports            Final evaluations
  theses                   User investment theses
  thesis_versions          Version history
  thesis_assumptions       Individual thesis assumptions
  monitoring_events        New evidence and changes
  watchlists               Followed companies
  notifications            User alerts
  model_versions           Model and prompt metadata
  evaluation_runs          Benchmark and historical tests

### Important relationships

-   A company has many securities and filings.
-   A company has many financial facts.
-   A research analysis belongs to one company.
-   A research analysis has one immutable research snapshot.
-   A research analysis has multiple agent runs.
-   An agent run creates multiple claims.
-   Claims reference multiple evidence records.
-   Verification results belong to claims.
-   A judge report evaluates a completed research session.
-   A thesis belongs to a user and company.
-   A thesis has multiple versions and assumptions.
-   Monitoring events can be associated with multiple theses.

Research snapshots and historical versions must not be overwritten.

------------------------------------------------------------------------

## 11. API Design

Initial REST API structure:

### Authentication

-   `POST /auth/register`
-   `POST /auth/login`
-   `POST /auth/logout`
-   `GET /users/me`

### Companies

-   `GET /companies/search`
-   `GET /companies/{company_id}`
-   `GET /companies/{company_id}/financials`
-   `GET /companies/{company_id}/filings`

### Research

-   `POST /research`
-   `GET /research`
-   `GET /research/{analysis_id}`
-   `GET /research/{analysis_id}/report`
-   `GET /research/{analysis_id}/claims`

### Debate

-   `POST /research/{analysis_id}/debate`
-   `GET /research/{analysis_id}/debate`
-   `GET /research/{analysis_id}/agents`

### Verification

-   `GET /research/{analysis_id}/verification`
-   `GET /claims/{claim_id}`

### Theses

-   `POST /theses`
-   `GET /theses`
-   `GET /theses/{thesis_id}`
-   `PATCH /theses/{thesis_id}`
-   `GET /theses/{thesis_id}/history`

### Monitoring

-   `GET /monitoring/events`
-   `GET /monitoring/companies`
-   `POST /monitoring/companies`

### Historical evaluation

-   `POST /historical/replay`
-   `GET /historical/evaluations/{evaluation_id}`

Long-running research should use background jobs and event streaming
rather than blocking HTTP requests.

------------------------------------------------------------------------

## 12. Security and Reliability

Security is a core product requirement, not a later enhancement.

### Account security

-   Secure authentication.
-   Password hashing.
-   Session management.
-   Rate limiting.
-   Role-based authorization.
-   Account recovery.

### Data security

-   Encryption in transit.
-   Encryption at rest.
-   Tenant isolation.
-   Restricted database access.
-   Secure secret management.
-   Data retention policies.
-   User data export and deletion.

### AI security

-   Treat filings and retrieved documents as untrusted input.
-   Prevent instructions embedded in documents from controlling agents.
-   Keep system prompts separate from source content.
-   Restrict agents to defined tools.
-   Validate all model outputs.
-   Prevent arbitrary code execution.
-   Audit important agent actions.

### Reliability

-   Retry failed data ingestion.
-   Cache appropriately.
-   Handle missing financial facts.
-   Detect stale market data.
-   Preserve previous successful analyses.
-   Monitor API failures and AI provider outages.

### Data provenance

Every financial value and material AI claim should have a traceable
source. A citation must resolve to the actual document and relevant
passage, not merely to a company homepage.

------------------------------------------------------------------------

## 13. Product Differentiation

THETA should compete through research methodology and transparency
rather than simply adding more AI agents.

Its differentiators are:

1.  Adversarial financial research.
2.  Independent evidence verification.
3.  A structured Claim Ledger.
4.  Explainable judging.
5.  User-owned investment thesis history.
6.  Historical research replay.
7.  Measurable AI evaluation.
8.  Continuous monitoring of research assumptions.

The long-term advantage should be the quality of the evidence and
evaluation infrastructure, not dependence on one particular AI model.

------------------------------------------------------------------------

## 14. Business Model

Proposed SaaS structure:

  -----------------------------------------------------------------------
  Plan                                Offering
  ----------------------------------- -----------------------------------
  Free                                Limited company research, debates
                                      and basic saved research

  Pro                                 More analyses, full debate
                                      workflow, detailed verification and
                                      thesis monitoring

  Premium                             Historical replay, advanced
                                      valuation tools, custom
                                      methodologies and extended research
                                      history

  Teams                               Shared research workspaces,
                                      watchlists, reports and
                                      collaboration

  Enterprise                          API access, integrations, advanced
                                      security and custom workflows
  -----------------------------------------------------------------------

Pricing should be determined after testing customer willingness to pay,
data licensing expenses and model costs.

------------------------------------------------------------------------

## 15. Development Roadmap

Build THETA in progressive milestones.

### Phase 1 --- Data Foundation

**Deliverables** - Repository and development environment. - Company
search. - Ticker resolution. - SEC integration. - Filing retrieval. -
XBRL extraction. - Financial calculations. - PostgreSQL schema.

**Acceptance criteria** - A supported company can be resolved
reliably. - Filing metadata is stored correctly. - Financial values
retain source and period metadata. - Core calculations pass unit tests.

### Phase 2 --- Company Intelligence

**Deliverables** - Company overview. - Financial dashboards. - Filing
explorer. - Financial comparisons. - Research snapshot generation.

**Acceptance criteria** - Users can inspect financial data. - Each
displayed figure has a source. - Reporting periods are clearly
identified. - Missing or inconsistent data is not silently fabricated.

### Phase 3 --- AI Research Committee

**Deliverables** - Bull Analyst. - Bear Analyst. - Debate
orchestration. - Structured outputs. - Claim Ledger. - Evidence
Auditor. - Independent Judge.

**Acceptance criteria** - Both agents receive the same underlying
research snapshot. - Claims have identifiable sources. - Unsupported
claims are labelled. - Judge reports explain their evaluations. - Draw
and inconclusive outcomes work.

### Phase 4 --- Thesis Management

**Deliverables** - Thesis creation. - Assumption tracking. - Thesis
version history. - Invalidation conditions. - Saved research reports.

**Acceptance criteria** - Users can preserve original assumptions. -
Every revision is traceable. - Research reports can be associated with
specific thesis versions.

### Phase 5 --- Continuous Monitoring

**Deliverables** - Filing monitoring. - New evidence detection. - Thesis
comparison. - Notifications. - Research updates.

**Acceptance criteria** - Newly available information is identified. -
Existing research is not silently overwritten. - Alerts identify the
source and affected assumption.

### Phase 6 --- Historical Evaluation

**Deliverables** - As-of-date research snapshots. - Historical replay. -
Agent benchmark suite. - Judge evaluation. - Forecast calibration.

**Acceptance criteria** - Future information cannot enter historical
snapshots. - Evaluations are reproducible. - Performance metrics are
clearly defined. - Benchmark limitations are documented.

### Phase 7 --- Production Launch

**Deliverables** - User authentication. - Subscription management. -
Secure deployment. - Usage limits. - Observability. - Documentation. -
Customer onboarding. - Backup and recovery procedures.

**Acceptance criteria** - Application is deployed reliably. - User data
is isolated. - Errors are observable. - Usage costs can be measured. -
Data-provider licensing is appropriate for the intended use.

------------------------------------------------------------------------

## 16. Testing and Evaluation Strategy

THETA must test both its software and its financial reasoning.

### Software testing

-   Unit testing.
-   API integration testing.
-   Database testing.
-   Authentication testing.
-   Data ingestion testing.
-   Frontend testing.
-   Load testing.
-   Security testing.

### Financial data testing

-   Compare extracted facts with source filings.
-   Test financial ratio formulas.
-   Test quarterly and annual period alignment.
-   Test missing values.
-   Test restatements.
-   Test units and currencies.
-   Test XBRL extensions.

### AI testing

Create a benchmark dataset containing historical research scenarios.

  -----------------------------------------------------------------------
  Metric                              What it measures
  ----------------------------------- -----------------------------------
  Claim accuracy                      Whether claims are factually
                                      correct

  Citation precision                  Whether cited passages support
                                      claims

  Citation completeness               Whether material claims have
                                      sources

  Contradiction detection             Whether opposing evidence is
                                      recognized

  Financial consistency               Whether numerical reasoning is
                                      sound

  Judge agreement                     Whether repeated evaluations are
                                      consistent

  Forecast calibration                Whether stated probabilities match
                                      outcomes over time
  -----------------------------------------------------------------------

Do not use the Judge's own verdict as the only ground truth. Where
possible, use independently established financial facts, expert-labelled
research cases and reproducible historical benchmarks.

------------------------------------------------------------------------

## 17. Risks and Mitigations

  -----------------------------------------------------------------------
  Risk                                Mitigation
  ----------------------------------- -----------------------------------
  Hallucinated financial information  Structured evidence retrieval,
                                      deterministic calculations and
                                      independent verification

  Weak or biased judging              Blind evaluation, fixed scoring
                                      rubrics, benchmark datasets and
                                      human review

  Incomplete financial data           Data provenance, missing-value
                                      handling and explicit coverage
                                      warnings

  Market data licensing               Select providers based on
                                      contractual rights, permitted
                                      caching, display and redistribution

  AI cost                             Model routing, caching, bounded
                                      debate rounds and token budgets

  Historical data leakage             Immutable as-of-date snapshots and
                                      publication-time filtering

  Regulatory exposure                 Define the initial product as
                                      research tooling, avoid
                                      personalized recommendations and
                                      obtain legal review

  Competition                         Build differentiated claim
                                      verification, historical
                                      reproducibility and thesis
                                      lifecycle capabilities
  -----------------------------------------------------------------------

------------------------------------------------------------------------

## 18. Initial Scope and Explicit Non-Goals

The first release should focus on: - US-listed equities. - SEC
filings. - Company fundamentals. - Financial ratios. - Bull/Bear
debate. - Claim verification. - Independent judging. - Research
reports. - Basic thesis storage.

Do not initially build: - Brokerage integration. - Automated trading. -
Options analysis. - Intraday trading signals. - Social investing
networks. - Portfolio optimization. - Complex predictive models. - Full
global market coverage. - Institutional portfolio management.

These can be considered after the core research workflow is reliable.

------------------------------------------------------------------------

## 19. Definition of a Successful Product

THETA is not successful simply because it can produce a debate.

It should demonstrate that:

1.  Its financial data is traceable.
2.  Its calculations are reproducible.
3.  Its AI claims are verifiable.
4.  Its opposing agents identify meaningful competing interpretations.
5.  Its Judge evaluates evidence rather than writing quality.
6.  Its research can be reproduced at a historical cutoff.
7.  Its monitoring system identifies changes to previous assumptions.
8.  Its users understand the limitations of the analysis.

The most important success metric is the proportion of material claims
that are accurate, correctly sourced and appropriately qualified.

------------------------------------------------------------------------

## 20. Final Product Direction

THETA should evolve through three major stages.

### Stage A --- Research Assistant

Collects company information, retrieves filings, calculates financial
indicators and produces structured research.

### Stage B --- Adversarial Research Platform

Introduces Bull, Bear, Auditor and Judge, producing transparent,
evidence-backed financial assessments.

### Stage C --- Continuous Research Intelligence

Maintains user theses, monitors new disclosures, evaluates historical
research and measures the reliability of its own AI system.

The ultimate objective is to make THETA a financial research environment
where users do not simply receive conclusions: they can inspect,
challenge, reproduce and revisit the reasoning behind them.

**THETA --- Research that survives scrutiny.**

------------------------------------------------------------------------

## 21. Foundational References

-   SEC EDGAR APIs: https://www.sec.gov/edgar/sec-api-documentation
-   SEC Developer Resources:
    https://www.sec.gov/about/developer-resources
-   SEC Company Filings: https://www.sec.gov/edgar/search/
-   Pydantic: https://docs.pydantic.dev/
-   FastAPI: https://fastapi.tiangolo.com/
-   PostgreSQL: https://www.postgresql.org/docs/
-   pgvector: https://github.com/pgvector/pgvector
-   Next.js: https://nextjs.org/docs
-   OpenTelemetry: https://opentelemetry.io/docs/

**Regulatory note:** Before commercializing investment research or
recommendations, obtain qualified legal advice on the applicable rules
in each target jurisdiction. A disclaimer alone does not determine
regulatory status.
