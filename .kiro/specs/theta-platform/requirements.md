# Requirements Document

## Introduction

THETA is an evidence-first financial research intelligence platform for self-directed investors and independent researchers. It collects SEC filing data, calculates financial metrics deterministically, runs an adversarial AI debate between Bull and Bear analysts, verifies every material claim through an Evidence Auditor, produces a scored evaluation through an Independent Judge, and maintains a versioned investment thesis workspace with continuous monitoring and historical replay capabilities.

The platform is built on Next.js (frontend), Python/FastAPI (backend), PostgreSQL, Redis, Celery, and the Claude API. The initial market is US-listed equities using SEC EDGAR as the primary data source.

## Glossary

| Term | Definition |
|---|---|
| **THETA** | The financial research intelligence platform described in this document |
| **Company** | A publicly traded entity identified by a CIK and one or more ticker symbols |
| **CIK** | SEC Central Index Key — the unique identifier EDGAR assigns to each registrant |
| **Filing** | An official document submitted to the SEC (10-K, 10-Q, 8-K, 20-F, etc.) |
| **Research Analysis** | A complete research session for one company at one point in time |
| **Research Snapshot** | An immutable, timestamped record of all inputs used for a Research Analysis |
| **Bull Analyst** | The AI agent tasked with constructing the strongest evidence-backed positive investment thesis |
| **Bear Analyst** | The AI agent tasked with constructing the strongest evidence-backed negative investment thesis |
| **Evidence Auditor** | The AI agent that independently verifies the factual accuracy of claims made during a debate |
| **Independent Judge** | The AI agent that evaluates both analyst arguments and produces a scored, reasoned verdict |
| **Claim** | A structured, verifiable statement produced by an analyst agent, stored in the Claim Ledger |
| **Claim Ledger** | The persistent store of all structured claims and their verification results for a Research Analysis |
| **Thesis** | A user-authored record of investment assumptions, catalysts and invalidation conditions for a Company |
| **Thesis Version** | An immutable snapshot of a Thesis at a specific point in time |
| **Monitoring Event** | A detected change in a Company's filings or financial data that may affect an active Thesis |
| **Historical Replay** | Reproduction of a Research Analysis using only data available as of a specified past date |
| **XBRL** | eXtensible Business Reporting Language — the structured data standard used in SEC filings |
| **Financial Fact** | A single reported financial value extracted from a Filing, tagged with period, unit and source |
| **Financial Calculation** | A derived metric computed deterministically from Financial Facts by the application |
| **Agent Run** | A single execution of one AI agent (Bull, Bear, Auditor, or Judge) within a Research Analysis |
| **Prompt Version** | A versioned identifier for the system prompt and instructions given to an AI agent |
| **SaaS** | Software as a Service — the subscription-based delivery model for THETA |

---

## Requirements

### Requirement 1: Company Search and Resolution

**User Story:** As a user, I want to search for a publicly traded company by name or ticker symbol so that I can begin researching it without knowing its internal identifiers.

#### Acceptance Criteria

1.1 WHEN a user submits a search query containing a company name or ticker symbol, THE system SHALL query SEC EDGAR's company search API and return a ranked list of matching companies including their CIK, name, ticker, and exchange.

1.2 WHEN a search query returns no results, THE system SHALL display a clear message indicating no matching companies were found and suggest refining the search.

1.3 WHEN a user selects a company from search results, THE system SHALL resolve and persist the company's CIK, ticker, exchange, and official name in the companies table.

1.4 IF a ticker symbol resolves to multiple companies across different exchanges, THEN THE system SHALL present all matches and require the user to select the intended company before proceeding.

1.5 THE system SHALL normalize all ticker symbols to uppercase before querying EDGAR.

---

### Requirement 2: Company Profile and Overview

**User Story:** As a user, I want to view a company's profile including its description, sector, industry, and key identifiers so that I have context before examining financial data.

#### Acceptance Criteria

2.1 WHEN a user opens a company page, THE system SHALL display the company name, CIK, ticker, exchange, sector, industry, and headquarters location sourced from SEC EDGAR submissions data.

2.2 WHEN a company profile is loaded, THE system SHALL display the most recent market capitalization if a licensed market data source is configured, or omit the field entirely if no licensed source is available.

2.3 IF SEC EDGAR submissions data does not contain a field required for the company profile, THEN THE system SHALL display a labeled placeholder indicating the data is unavailable rather than fabricating a value.

2.4 THE system SHALL cache company profile data locally and record the retrieval timestamp so that staleness can be detected.

---

### Requirement 3: Financial Statements Display

**User Story:** As a user, I want to view a company's income statement, balance sheet, and cash flow statement for multiple periods so that I can assess its financial trajectory.

#### Acceptance Criteria

3.1 WHEN a user views a company's financial statements, THE system SHALL display income statement, balance sheet, and cash flow statement data extracted from XBRL filings, labelled with the reporting period and fiscal year.

3.2 THE system SHALL support both annual (10-K) and quarterly (10-Q) financial statement views with a toggle between them.

3.3 WHEN displaying a financial value, THE system SHALL record and make inspectable: the metric name, XBRL taxonomy tag, value, unit, reporting period, filing accession number, and source document.

3.4 IF a financial value is restated in a later filing, THEN THE system SHALL display the most recent reported value and indicate that a restatement occurred, linking to both the original and restated filing.

3.5 IF a required financial value is missing from XBRL data for a given period, THEN THE system SHALL display a labeled gap rather than interpolating or fabricating the value.

3.6 THE system SHALL display at least four consecutive reporting periods side by side to enable trend analysis.

---

### Requirement 4: Financial Indicators Calculation

**User Story:** As a user, I want to see calculated financial ratios and metrics so that I can assess a company's performance without performing manual calculations.

#### Acceptance Criteria

4.1 THE system SHALL calculate the following metrics deterministically in Python using Financial Facts as inputs: revenue growth, gross margin, operating margin, net profit margin, earnings per share, return on equity, return on invested capital, debt-to-equity, free cash flow, price-to-earnings, price-to-sales, and enterprise value multiples.

4.2 WHEN displaying a calculated Financial Calculation, THE system SHALL make inspectable: the formula used, the input Financial Facts and their values, the reporting periods used, and the result.

4.3 IF a denominator in a Financial Calculation is zero or negative where the formula is undefined, THEN THE system SHALL display the metric as not calculable with an explanation, rather than producing an error or a misleading value.

4.4 IF input Financial Facts for a calculation span incompatible reporting periods, THEN THE system SHALL flag the inconsistency and not silently produce a combined figure.

4.5 THE system SHALL record each Financial Calculation with its formula identifier, input fact references, computed value, unit, and timestamp.

---

### Requirement 5: Filing Explorer

**User Story:** As a user, I want to browse and search a company's SEC filings so that I can inspect the original source documents behind the financial data.

#### Acceptance Criteria

5.1 WHEN a user opens the filing explorer for a company, THE system SHALL list all available filings retrieved from EDGAR including type, accession number, filing date, and reporting period.

5.2 THE system SHALL support browsing the following filing types: 10-K, 10-Q, 8-K, 20-F, and their amendments.

5.3 WHEN a user selects a filing, THE system SHALL display its parsed sections with the ability to navigate between sections and search for text within the document.

5.4 THE system SHALL preserve and display the EDGAR accession number and filing date for every document shown, so that users can independently verify the source.

5.5 IF a filing document cannot be retrieved or parsed, THEN THE system SHALL display an error message identifying the accession number and the reason for failure, without substituting fabricated content.

---

### Requirement 6: SEC Data Ingestion

**User Story:** As a data engineer operating THETA, I want company filings and XBRL facts to be ingested reliably from SEC EDGAR so that the platform always has current and correctly attributed financial data.

#### Acceptance Criteria

6.1 WHEN a company is first resolved, THE system SHALL initiate a background ingestion job that retrieves the company's submission history, filing metadata, and available XBRL company facts from SEC EDGAR.

6.2 THE system SHALL normalize all ingested Financial Facts to include: company identifier, metric name, original XBRL taxonomy tag, value, unit, reporting period start, reporting period end, fiscal year, fiscal quarter, filing accession number, source document URL, and publication timestamp.

6.3 IF an SEC EDGAR API request fails, THEN THE system SHALL retry with exponential backoff up to three times before recording the failure and alerting the operations team.

6.4 THE system SHALL respect SEC EDGAR's rate limiting requirements, sending no more than ten requests per second from a single IP address and including a compliant User-Agent header identifying the application.

6.5 WHEN ingesting XBRL data, THE system SHALL handle company-specific extension taxonomy tags without discarding them, storing the original tag name alongside any standard taxonomy mapping.

6.6 THE system SHALL record the retrieval timestamp for every ingested document so that data freshness can be determined at any future point.

---

### Requirement 7: Research Snapshot Creation

**User Story:** As a user, I want to initiate a research analysis for a company and have all input data frozen at that moment so that the analysis is reproducible and not affected by later data changes.

#### Acceptance Criteria

7.1 WHEN a user initiates a Research Analysis, THE system SHALL create an immutable Research Snapshot containing: company profile, selected reporting period, all relevant Financial Facts and Financial Calculations, filing metadata, evidence references, model version, and prompt versions for all agents.

7.2 THE system SHALL assign each Research Snapshot a unique identifier and record the creation timestamp.

7.3 AFTER a Research Snapshot is created, THE system SHALL NOT modify its contents under any circumstances, including when newer financial data becomes available.

7.4 WHEN a Research Analysis is reproduced, THE system SHALL use only the data contained in the original Research Snapshot, not current data.

7.5 THE system SHALL record the data freshness information (retrieval timestamp of each source) within the Research Snapshot so that staleness is auditable.

---

### Requirement 8: Adversarial Debate — Bull and Bear Agents

**User Story:** As a user, I want Bull and Bear AI analysts to independently investigate a company and produce competing investment theses so that I can examine both sides of the investment argument.

#### Acceptance Criteria

8.1 WHEN a Research Analysis begins, THE system SHALL provide both the Bull Analyst and Bear Analyst with identical copies of the Research Snapshot as their sole input.

8.2 THE system SHALL run Bull and Bear opening argument generation independently and in parallel, ensuring neither agent has access to the other's output during opening argument preparation.

8.3 WHEN generating arguments, THE system SHALL instruct the Bull Analyst to identify financial strengths, growth opportunities, competitive advantages, and positive catalysts, while acknowledging serious negative evidence.

8.4 WHEN generating arguments, THE system SHALL instruct the Bear Analyst to identify financial weaknesses, risks, declining metrics, and competitive threats, while acknowledging positive financial evidence.

8.5 THE system SHALL enforce the following debate sequence: opening arguments → exchange of opposing arguments → Bull rebuttal → Bear rebuttal → closing arguments → Auditor verification → Judge evaluation.

8.6 WHEN an agent produces output, THE system SHALL validate it against the agent output contract using Pydantic before accepting it, rejecting any response that does not conform to the required schema.

8.7 IF an agent invents a financial figure not present in the Research Snapshot, THE system SHALL flag the claim as unsupported during the Auditor phase.

8.8 THE system SHALL store each Agent Run with: agent ID, analysis ID, prompt version, model identifier, generation settings, input snapshot reference, structured output, and timestamp.

8.9 THE system SHALL label all agent forecasts as forecasts and all management statements as management statements, distinguishing them from independently verified facts.

---

### Requirement 9: Claim Ledger

**User Story:** As a user, I want every material claim made by the Bull or Bear analyst to be recorded in a structured Claim Ledger so that I can trace each assertion back to its source.

#### Acceptance Criteria

9.1 WHEN an agent produces a material statement during a debate, THE system SHALL extract and store it as a Claim containing: claim ID, agent ID, claim text, claim category, referenced source, filing accession number where applicable, document section, source publication date, supporting passage, relevant financial values, verification result, and confidence and limitations.

9.2 THE system SHALL classify every Claim into exactly one of the following categories: reported financial fact, derived financial calculation, management statement, historical observation, forecast, analytical inference, opinion, or external contextual claim.

9.3 WHEN a Claim is created, THE system SHALL set its verification result to pending until the Evidence Auditor processes it.

9.4 THE system SHALL prevent agents from modifying or deleting Claim records after they are written.

9.5 THE system SHALL make the full Claim Ledger for a Research Analysis accessible to users through the Debate Room interface and the claims API endpoint.

---

### Requirement 10: Evidence Auditor

**User Story:** As a user, I want an Evidence Auditor to independently verify the claims made by both analysts so that I can distinguish well-supported assertions from speculation.

#### Acceptance Criteria

10.1 WHEN the debate reaches the Auditor phase, THE system SHALL run the Evidence Auditor against every Claim in the Claim Ledger for that Research Analysis.

10.2 THE system SHALL instruct the Evidence Auditor to follow this verification process for each Claim: extract the claim, identify its type, retrieve the referenced source from the Research Snapshot, check the document and reporting period, compare numerical values, examine surrounding context, check for contradictory information, and produce a structured verification result.

10.3 THE system SHALL assign each verified Claim exactly one of the following statuses: Verified, Partially Supported, Contradicted, Unsupported, Not Independently Verifiable, or Stale Information.

10.4 THE system SHALL instruct the Auditor to distinguish between a claim that lacks supporting evidence (Unsupported) and a claim for which contradictory evidence exists (Contradicted).

10.5 WHEN the Auditor references a source, THE system SHALL record the source using the following authority hierarchy: regulatory filings and official disclosures first, then company-reported financial statements, official company announcements, licensed financial data providers, credible secondary publications, and other contextual sources last.

10.6 THE system SHALL store each verification result linked to its Claim, including the evidence passage examined, the source document, the authority level, and the auditor's confidence assessment.

10.7 IF the Evidence Auditor produces output that does not conform to the required Pydantic schema, THEN THE system SHALL reject it, log the failure, and retry the verification for that Claim up to two times before marking it as Not Independently Verifiable.

---

### Requirement 11: Independent Judge

**User Story:** As a user, I want an Independent Judge to evaluate both analyst arguments based on evidence quality and reasoning rather than writing style, so that I receive an objective assessment of the debate.

#### Acceptance Criteria

11.1 WHEN the Auditor phase is complete, THE system SHALL provide the Independent Judge with the complete debate transcript, all Claims, all verification results, and the Research Snapshot.

11.2 THE system SHALL instruct the Judge to evaluate both agents using the following weighted criteria: financial accuracy (30%), evidence quality (25%), logical reasoning (20%), counterargument handling (15%), and uncertainty recognition (10%).

11.3 THE system SHALL instruct the Judge to produce a verdict with all of the following fields: overall conclusion, Bull score, Bear score, strongest Bull argument, strongest Bear argument, list of unsupported claims, list of contradicted claims, important unresolved questions, key financial risks, evidence references, and research limitations.

11.4 THE system SHALL permit the Judge to reach any of the following outcomes: Bull has stronger evidence, Bear has stronger evidence, both arguments are similarly supported, or evidence is insufficient to determine a winner.

11.5 THE system SHALL NOT instruct the Judge to always select a winner, permitting draw and inconclusive verdicts.

11.6 THE system SHALL store the Judge report linked to its Research Analysis and make it available through the judge reports API endpoint.

11.7 WHEN displaying a Judge report, THE system SHALL include a disclaimer stating that the verdict assesses argument quality and is not a recommendation to buy, sell, or hold any security.

11.8 IF the Judge produces output that does not conform to the required Pydantic schema, THEN THE system SHALL reject it, log the failure, and retry the Judge evaluation up to two times before recording the analysis as incomplete.

---

### Requirement 12: Investment Thesis Management

**User Story:** As a user, I want to create and maintain investment theses with versioned history so that I can track how my assumptions evolve over time.

#### Acceptance Criteria

12.1 WHEN a user creates a Thesis, THE system SHALL record: the company, thesis title, positive assumptions, negative assumptions, investment horizon, expected catalysts, and conditions that would invalidate the thesis.

12.2 THE system SHALL assign each Thesis one of the following statuses: Draft, Under Review, Active, Strengthened, Weakened, Invalidated, or Archived.

12.3 WHEN a user modifies a Thesis, THE system SHALL create a new Thesis Version storing the previous version, updated version, timestamp, reason for change, and supporting evidence, preserving the original version unmodified.

12.4 THE system SHALL allow users to retrieve the complete version history of any Thesis, with each version clearly distinguished by its timestamp and change reason.

12.5 THE system SHALL allow a Research Analysis to be associated with a specific Thesis Version, linking the debate outcome to the thesis state at the time of analysis.

12.6 THE system SHALL prevent automatic modification of a user's original Thesis or any Thesis Version by any automated process.

12.7 IF a user has no Theses for a company, THE system SHALL present the option to create one from the company page and from the Research Analysis results page.

---

### Requirement 13: Thesis Monitoring

**User Story:** As a user, I want THETA to alert me when new filings or financial data changes affect assumptions in my active investment theses so that I can keep my research current.

#### Acceptance Criteria

13.1 WHEN a new filing is published to SEC EDGAR for a company that a user is monitoring, THE system SHALL retrieve and ingest the filing within 24 hours of its publication timestamp.

13.2 WHEN a new filing is ingested, THE system SHALL compare new financial facts and management disclosures against the saved assumptions of all active Theses linked to that company.

13.3 WHEN a comparison identifies a meaningful change to a saved assumption, THE system SHALL create a Monitoring Event recording: the new filing accession number, the affected assumption, the nature of the change, the previous value, the new value, and the detection timestamp.

13.4 WHEN a Monitoring Event is created, THE system SHALL send a notification to the thesis owner identifying the affected Thesis, the source filing, and the affected assumption.

13.5 THE system SHALL NOT automatically update, overwrite, or rewrite any Thesis or Thesis Version as a result of monitoring activity.

13.6 WHEN a user views a Monitoring Event, THE system SHALL present the new evidence and allow the user to manually update the Thesis or dismiss the event.

13.7 IF a monitoring comparison cannot determine whether a change is meaningful, THE system SHALL surface the new data to the user and indicate uncertainty rather than silently discarding it.

---

### Requirement 14: Historical Research Replay

**User Story:** As a user, I want to reproduce a research analysis as of a past date using only information that was publicly available at that cutoff so that I can evaluate how well THETA's research would have performed historically.

#### Acceptance Criteria

14.1 WHEN a user initiates a Historical Replay, THE system SHALL accept a company selection, a historical analysis date, and a filing availability cutoff date as inputs.

14.2 WHEN constructing the Research Snapshot for a Historical Replay, THE system SHALL include only filings whose EDGAR acceptance timestamp is on or before the specified cutoff date.

14.3 THE system SHALL record in every Historical Replay snapshot: source publication timestamps, filing acceptance timestamps, retrieval timestamps, data version, model version, and prompt version.

14.4 THE system SHALL prevent any information published after the cutoff date from entering a Historical Replay snapshot, including financial facts from later filings and market data timestamped after the cutoff.

14.5 WHEN a Historical Replay is complete, THE system SHALL produce evaluation metrics including: Bull argument quality, Bear argument quality, financial claim accuracy, citation accuracy, Judge consistency, forecast calibration where applicable, missed risks, and missed opportunities.

14.6 THE system SHALL make Historical Replay evaluations reproducible: re-running the same replay with the same inputs, model version, and prompt version SHALL produce structurally identical results.

14.7 IF an evaluation benchmark requires ground-truth data that was not publicly available at the cutoff date, THEN THE system SHALL document this limitation explicitly in the evaluation report rather than silently using post-cutoff information.

---

### Requirement 15: User Authentication and Account Management

**User Story:** As a user, I want to register, log in securely, and manage my account so that my research, theses, and data are private and accessible only to me.

#### Acceptance Criteria

15.1 THE system SHALL support user registration with email and password, hashing passwords using a secure algorithm (bcrypt or Argon2) before storage.

15.2 WHEN a user logs in, THE system SHALL issue a short-lived JWT access token and a longer-lived refresh token, storing the refresh token securely.

15.3 THE system SHALL enforce rate limiting on authentication endpoints, blocking further attempts after five consecutive failed login attempts within a ten-minute window.

15.4 THE system SHALL isolate all user data at the application layer, preventing any user from accessing another user's theses, analyses, or monitoring configurations.

15.5 THE system SHALL provide endpoints for users to export their personal data and to request permanent account deletion, purging all personally identifiable information.

15.6 WHERE a user holds the Admin role, THE system SHALL grant access to user management, system health, and usage monitoring endpoints not available to standard users.

---

### Requirement 16: Subscription and Usage Management

**User Story:** As a user, I want to know what my subscription plan permits and have the platform enforce those limits so that I understand what I am paying for.

#### Acceptance Criteria

16.1 THE system SHALL enforce usage limits per subscription plan: Free (limited research analyses and debates), Pro (full debate workflow and thesis monitoring), Premium (historical replay and advanced valuation tools), Teams (shared workspaces and collaboration), and Enterprise (API access and custom workflows).

16.2 WHEN a user exceeds a plan limit, THE system SHALL display a clear message identifying the limit reached and presenting an upgrade path, without silently dropping the request.

16.3 THE system SHALL record per-user consumption of research analyses, debate runs, and monitoring slots so that billing and limit enforcement are based on auditable counts.

16.4 IF a subscription expires or a payment fails, THEN THE system SHALL downgrade the account to Free-tier limits and notify the user, without deleting existing research data.

---

### Requirement 17: Security and Data Integrity

**User Story:** As a platform operator, I want all data in transit and at rest to be encrypted, all AI inputs sanitized, and all agent outputs validated so that the platform is safe to operate.

#### Acceptance Criteria

17.1 THE system SHALL encrypt all data in transit using TLS 1.2 or higher.

17.2 THE system SHALL treat all SEC filing content and retrieved documents as untrusted input, sanitizing them before passing content to AI agents to prevent prompt injection.

17.3 THE system SHALL keep AI agent system prompts strictly separate from retrieved document content in all API calls to the AI provider.

17.4 THE system SHALL validate all AI agent outputs using Pydantic schemas before accepting them into the database.

17.5 THE system SHALL audit and log all agent actions including agent ID, analysis ID, action type, timestamp, and input/output sizes, storing logs in append-only storage.

17.6 THE system SHALL store all application secrets (API keys, database credentials) in environment variables or a secrets manager, never in source code or version control.

17.7 THE system SHALL implement role-based authorization, checking permissions on every protected API endpoint before processing the request.

---

### Requirement 18: Observability and Reliability

**User Story:** As a platform operator, I want errors, performance issues, and AI provider outages to be detectable and recoverable so that users experience a reliable service.

#### Acceptance Criteria

18.1 THE system SHALL emit structured logs and traces using OpenTelemetry, capturing request IDs, latencies, error codes, and agent execution times.

18.2 THE system SHALL report unhandled exceptions and critical errors to a configured error tracking service (Sentry or equivalent).

18.3 WHEN an AI provider API call fails, THE system SHALL retry with exponential backoff up to three times and, if all retries fail, record the Agent Run as failed without corrupting the Research Analysis state.

18.4 WHEN a background ingestion job fails, THE system SHALL record the failure, preserve any partial results already written, and make the failure visible through the operations dashboard.

18.5 THE system SHALL cache SEC EDGAR API responses appropriately to reduce redundant requests and maintain availability during transient EDGAR outages.

18.6 IF a Research Analysis cannot be completed due to an infrastructure failure, THEN THE system SHALL preserve the Research Snapshot and allow the analysis to be retried without data loss.
