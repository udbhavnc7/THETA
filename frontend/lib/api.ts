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
