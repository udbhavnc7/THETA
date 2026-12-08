/**
 * Tiny typed fetch wrapper around the THETA FastAPI backend.
 *
 * Set NEXT_PUBLIC_API_URL to point at a deployed API
 * (e.g. https://theta-api-mgz8.onrender.com); it defaults to localhost.
 */

export const API_BASE = (() => {
  const explicit = process.env.NEXT_PUBLIC_API_URL
  if (explicit) return explicit.replace(/\/$/, "")
  // Same-origin deployment (frontend served by the FastAPI app).
  if (typeof window !== "undefined" && window.location.port === "3000") {
    return "http://localhost:8000"
  }
  return ""
})()

export class ApiError extends Error {
  status: number

  constructor(status: number, message: string) {
    super(message)
    this.status = status
  }
}

// ── Token storage ───────────────────────────────────────────────────────

const ACCESS_KEY = "theta_access_token"
const REFRESH_KEY = "theta_refresh_token"

export function getAccessToken(): string | null {
  if (typeof window === "undefined") return null
  return window.localStorage.getItem(ACCESS_KEY)
}

export function setTokens(access: string, refresh: string): void {
  window.localStorage.setItem(ACCESS_KEY, access)
  window.localStorage.setItem(REFRESH_KEY, refresh)
}

export function clearTokens(): void {
  window.localStorage.removeItem(ACCESS_KEY)
  window.localStorage.removeItem(REFRESH_KEY)
}

export async function api<T>(path: string, init?: RequestInit): Promise<T> {
  const token = getAccessToken()
  const response = await fetch(`${API_BASE}${path}`, {
    ...init,
    cache: "no-store",
    headers: {
      "Content-Type": "application/json",
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
      ...(init?.headers ?? {}),
    },
  })

  if (!response.ok) {
    const text = await response.text().catch(() => "")
    throw new ApiError(response.status, text || response.statusText)
  }

  return (await response.json()) as T
}

// ── Shared shapes (only the fields the UI reads) ─────────────────────────

export type CompanyProfile = {
  id: string
  cik: string
  name: string
  sector: string | null
  industry: string | null
  hq: string | null
  exchange: string | null
  ticker: string | null
  created_at: string
  ingestion_status?: string
  ingestion_error?: string | null
  last_ingested_at?: string | null
}

export type SearchHit = {
  cik: string
  name: string
  ticker: string | null
  exchange: string | null
  tickers: string[]
  exchanges: string[]
  is_exact_ticker_match: boolean
}

export type SearchResponse = {
  query: string
  total: number
  results: SearchHit[]
  message: string | null
}

export type ThesisSummary = {
  id: string
  thesis_id: string
  company_id: string
  title: string
  status: string
  investment_horizon: string | null
  created_at: string | null
  version_count: number
}

export type ThesisVersion = {
  id: string
  version_number: number
  content: string
  assumptions: string[]
  catalysts: string[]
  invalidation_reason: string | null
  created_at: string | null
}

export type ThesisDetail = ThesisSummary & {
  catalysts: string[]
  assumptions_json: string[]
  change_reason: string | null
  updated_at: string | null
  versions: ThesisVersion[]
  current_version: ThesisVersion | null
}

export type AnalysisStatus = {
  analysis_id: string
  company_id: string
  status: string
  model_version: string
  prompt_version: string
  as_of?: string | null
  error_message: string | null
  created_at: string | null
  started_at: string | null
  completed_at: string | null
  claim_count: number
  debate_message_count: number
  verdict: string | null
  overall_score: number | null
  key_findings: string[]
  disclaimer_text: string | null
  agent_runs: {
    id: string
    agent_type: string
    agent_name: string | null
    status: string
    started_at: string | null
    completed_at: string | null
    error_message: string | null
  }[]
}

export type FilingSummary = {
  id: string
  accession_number: string
  form_type: string
  filing_date: string | null
  period_of_report: string | null
  document_url: string | null
}

export type FinancialFact = {
  metric_name: string
  xbrl_tag: string
  value: number | null
  unit: string | null
  period_start: string | null
  period_end: string | null
  fiscal_year: number | null
  fiscal_quarter: number | null
}

export type CalculationResult = {
  formula_id: string
  metric_name: string
  result: number | null
  unit: string | null
  period_start: string | null
  period_end: string | null
  error_code: string | null
  formula_description: string
  inputs_used: Record<string, unknown> | null
  input_fact_ids: string[] | null
}

export type FundamentalPeriod = {
  period_end: string
  fiscal_year: number
  revenue: number | null
  gross_profit: number | null
  cogs: number | null
  operating_income: number | null
  net_income: number | null
  eps: number | null
  operating_cash_flow: number | null
  capex: number | null
  free_cash_flow: number | null
  equity: number | null
  total_debt: number | null
  cash: number | null
  gross_margin: number | null
  operating_margin: number | null
  net_margin: number | null
  fcf_margin: number | null
  debt_to_equity: number | null
  revenue_growth: number | null
  unit: string
}

export type BriefObservation = {
  label: string
  display: string
  detail: string
  direction: "positive" | "negative" | "neutral"
  value: number | null
  evidence: string | null
}

export type CompanyBrief = {
  headline: string
  observations: BriefObservation[]
  watchpoints: string[]
  coverage: {
    annual_periods: number
    latest_period_end: string | null
    facts: number
    filings: number
  }
  unavailable_ratios: {
    formula_id: string
    metric_name: string
    reason: string
  }[]
  disclaimer: string
}

export type FundamentalsResponse = {
  company: {
    id: string
    cik: string
    name: string
    ticker: string | null
    exchange: string | null
    sector: string | null
    industry: string | null
    hq: string | null
  }
  series: FundamentalPeriod[]
  ratios: CalculationResult[]
  brief: CompanyBrief
  coverage: {
    facts: number
    filings: number
    annual_periods: number
  }
}

export type DebateMessage = {
  id: string
  stage: "opening" | "rebuttal" | "closing" | string
  round_index: number
  agent_type: "bull" | "bear" | string
  agent_name: string | null
  role: string
  content: Record<string, unknown>
  created_at: string | null
}

export type DebateMessagesResponse = {
  analysis_id: string
  messages: DebateMessage[]
  total: number
  stage_counts: Record<string, number>
}

export type ThesisAnalysis = {
  analysis_id: string
  company_id: string
  thesis_version_id: string | null
  thesis_version_number: number | null
  status: string
  verdict: string | null
  overall_score: number | null
  as_of: string | null
  model_version: string
  created_at: string | null
  completed_at: string | null
}

export type ClaimEvidence = {
  accession_number: string | null
  filing_id: string | null
  section_name: string | null
  item_number: string | null
  source_url: string | null
  excerpt: string | null
  evidence_type: string | null
  extracted_value: number | null
}

export type ClaimEntry = {
  id: string
  claim_id: string
  category: string
  statement: string
  position: string | null
  verification_status: string
  auditor_run_id: string | null
  judge_score: number | null
  judge_disclaimer: string | null
  created_at: string | null
  evidence: ClaimEvidence[]
  verification: {
    result: string
    justification: string | null
    period_check: string | null
    context_check: string | null
    checked_at: string | null
  } | null
}

export type ClaimsResponse = {
  analysis_id: string
  claims: ClaimEntry[]
  total: number
  status_counts: Record<string, number>
}

export type JudgeReport = {
  overall_score: number
  score_breakdown: Record<string, number | null>
  verdict: string
  disclaimer_text: string
  key_findings: string[]
  written_at: string | null
  analysis_id?: string
  company_id?: string
  model_version?: string
  prompt_version?: string
  analysis_completed_at?: string | null
  verification_summary?: Record<string, number> | null
  claim_count?: number | null
  judge_fallback?: boolean
  bull_score?: number | null
  bear_score?: number | null
  strongest_bull_argument?: string | null
  strongest_bear_argument?: string | null
  unsupported_claims?: string[]
  contradicted_claims?: string[]
  unresolved_questions?: string[]
  financial_risks?: string[]
  limitations?: string | null
}
