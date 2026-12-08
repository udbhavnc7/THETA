"use client"

import Link from "next/link"
import { useRouter, useSearchParams } from "next/navigation"
import { FormEvent, Suspense, useCallback, useEffect, useRef, useState } from "react"

import TopBar from "../../components/TopBar"
import {
  CalculationResult,
  CompanyProfile,
  FilingSummary,
  FundamentalsResponse,
  FundamentalPeriod,
  ThesisSummary,
  api,
  getAccessToken,
} from "../../lib/api"

type Tab = "overview" | "financials" | "filings"

type CompanyAnalysis = {
  analysis_id: string
  status: string
  verdict: string | null
  overall_score: number | null
  as_of?: string | null
  created_at: string | null
}

type Watchlist = {
  id: string
  name: string
  company_count: number
}

const TABS: [Tab, string][] = [
  ["overview", "Overview"],
  ["financials", "Financials"],
  ["filings", "Filings"],
]

// ---------------------------------------------------------------------------
// Formatting helpers
// ---------------------------------------------------------------------------

function money(value: number | null | undefined, unit = "USD"): string {
  if (value === null || value === undefined) return "—"
  const sign = value < 0 ? "-" : ""
  const amount = Math.abs(value)
  if (unit && unit !== "USD") return `${sign}${amount.toLocaleString()} ${unit}`
  if (amount >= 1_000_000_000_000) return `${sign}$${(amount / 1_000_000_000_000).toFixed(2)}T`
  if (amount >= 1_000_000_000) return `${sign}$${(amount / 1_000_000_000).toFixed(2)}B`
  if (amount >= 1_000_000) return `${sign}$${(amount / 1_000_000).toFixed(2)}M`
  if (amount >= 1_000) return `${sign}$${(amount / 1_000).toFixed(1)}K`
  return `${sign}$${amount.toFixed(2)}`
}

function percent(value: number | null | undefined, digits = 1): string {
  if (value === null || value === undefined) return "—"
  return `${value.toFixed(digits)}%`
}

function ratio(value: number | null | undefined): string {
  if (value === null || value === undefined) return "—"
  return `${value.toFixed(2)}×`
}

function eps(value: number | null | undefined): string {
  if (value === null || value === undefined) return "—"
  return `$${value.toFixed(2)}`
}

function ratioDisplay(item: CalculationResult): string {
  if (item.result === null) return "Unavailable"
  if (item.unit === "%") return percent(item.result, 2)
  if (item.unit === "x") return ratio(item.result)
  if (item.unit === "USD/shares") return `$${item.result.toFixed(2)}`
  if (item.unit === "USD") return money(item.result)
  return `${item.result.toLocaleString(undefined, { maximumFractionDigits: 2 })}${
    item.unit ? ` ${item.unit}` : ""
  }`
}

// ---------------------------------------------------------------------------
// Small visual components
// ---------------------------------------------------------------------------

function RevenueBars({ series }: { series: FundamentalPeriod[] }) {
  const rows = series.filter((item) => item.revenue !== null)
  if (rows.length === 0) return null
  const max = Math.max(...rows.map((item) => item.revenue ?? 0))
  return (
    <div className="card p-6">
      <div className="mb-8 flex items-end justify-between">
        <div>
          <p className="eyebrow mb-2">Revenue history</p>
          <p className="display text-2xl">Annual reported revenue</p>
        </div>
        <span className="tag">{rows.length} periods</span>
      </div>
      <div className="flex h-44 items-end gap-3">
        {rows.map((item) => {
          const growth = item.revenue_growth
          return (
            <div key={item.period_end} className="group flex flex-1 flex-col items-center gap-2">
              <div className="relative flex h-32 w-full items-end justify-center">
                <div
                  className="w-full max-w-[54px] bg-gradient-to-t from-white/25 to-white/80 transition-opacity duration-300 group-hover:from-white/40 group-hover:to-white"
                  style={{ height: `${Math.max(4, ((item.revenue ?? 0) / max) * 100)}%` }}
                  title={`${money(item.revenue, item.unit)} · FY${item.fiscal_year}`}
                />
              </div>
              <span className="mono text-[9px] uppercase tracking-[0.15em] text-white/35">
                FY{item.fiscal_year}
              </span>
              <span className="mono text-[9px] text-white/25">
                {growth === null ? "—" : `${growth > 0 ? "+" : ""}${growth.toFixed(1)}%`}
              </span>
            </div>
          )
        })}
      </div>
    </div>
  )
}

function DirectionDot({ direction }: { direction: string }) {
  if (direction === "negative") {
    return <span className="mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full border border-white/50" />
  }
  return (
    <span
      className={`mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full ${
        direction === "positive" ? "bg-white" : "bg-white/30"
      }`}
    />
  )
}

// ---------------------------------------------------------------------------
// Page
// ---------------------------------------------------------------------------

function CompanyContent() {
  const searchParams = useSearchParams()
  const companyId = searchParams.get("id")
  const router = useRouter()

  const [company, setCompany] = useState<CompanyProfile | null>(null)
  const [fundamentals, setFundamentals] = useState<FundamentalsResponse | null>(null)
  const [filings, setFilings] = useState<FilingSummary[] | null>(null)
  const [analyses, setAnalyses] = useState<CompanyAnalysis[] | null>(null)
  const [theses, setTheses] = useState<ThesisSummary[] | null>(null)
  const [watchlists, setWatchlists] = useState<Watchlist[] | null>(null)
  const [watchlistId, setWatchlistId] = useState("")
  const [watchlistMessage, setWatchlistMessage] = useState<string | null>(null)
  const [ingesting, setIngesting] = useState(false)
  const [ingestMessage, setIngestMessage] = useState<string | null>(null)
  const [tab, setTab] = useState<Tab>("overview")
  const [error, setError] = useState<string | null>(null)

  const [starting, setStarting] = useState(false)
  const [asOf, setAsOf] = useState("")

  const [thesisTitle, setThesisTitle] = useState("")
  const [thesisHorizon, setThesisHorizon] = useState("")
  const [thesisAssumptions, setThesisAssumptions] = useState("")
  const [thesisCatalysts, setThesisCatalysts] = useState("")
  const [creatingThesis, setCreatingThesis] = useState(false)

  const load = useCallback(() => {
    if (!companyId) {
      setError("No company selected.")
      return
    }
    setCompany(null)
    setFundamentals(null)
    setFilings(null)
    setAnalyses(null)
    setTheses(null)
    setError(null)

    api<CompanyProfile>(`/api/v1/companies/${companyId}`)
      .then(setCompany)
      .catch((err) =>
        setError(err instanceof Error ? err.message : "Failed to load company"),
      )
    api<FundamentalsResponse>(`/api/v1/companies/${companyId}/fundamentals`)
      .then(setFundamentals)
      .catch(() => setFundamentals(null))
    api<{ filings: FilingSummary[] }>(`/api/v1/companies/${companyId}/filings`)
      .then((data) => setFilings(data.filings))
      .catch(() => setFilings([]))
    api<{ analyses: CompanyAnalysis[] }>(
      `/api/v1/research/?company_id=${companyId}&limit=6`,
    )
      .then((data) => setAnalyses(data.analyses))
      .catch(() => setAnalyses([]))
    api<{ theses: ThesisSummary[] }>(`/api/v1/theses/?company_id=${companyId}`)
      .then((data) => setTheses(data.theses))
      .catch(() => setTheses([]))

    if (getAccessToken()) {
      api<{ watchlists: Watchlist[] }>("/api/v1/monitoring/watchlists")
        .then((data) => {
          setWatchlists(data.watchlists)
          if (data.watchlists.length > 0) setWatchlistId(data.watchlists[0].id)
        })
        .catch(() => setWatchlists([]))
    }
  }, [companyId])

  useEffect(load, [load])

  // Opening a stock with no SEC data should start loading it automatically,
  // once per company per visit.  The ingest endpoint is idempotent, and the
  // coverage poll below takes over from here.
  const autoIngestRef = useRef<string | null>(null)
  useEffect(() => {
    if (!companyId || !fundamentals || ingesting) return
    if (fundamentals.coverage.facts > 0) return
    if (autoIngestRef.current === companyId) return
    autoIngestRef.current = companyId
    void startIngestion()
    // startIngestion is stable enough for this one-shot trigger.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [companyId, fundamentals, ingesting])

  // Poll while on-demand EDGAR ingestion runs.  The endpoint starts the work
  // after responding, so the page watches the coverage count rather than
  // holding a long HTTP request open.
  useEffect(() => {
    if (!ingesting || !companyId) return
    let cancelled = false
    let attempts = 0
    const interval = setInterval(async () => {
      attempts += 1
      try {
        const data = await api<FundamentalsResponse>(
          `/api/v1/companies/${companyId}/fundamentals`,
        )
        if (cancelled) return
        setFundamentals(data)
        if (data.coverage.facts > 0) {
          setIngesting(false)
          setIngestMessage("SEC data loaded.")
          clearInterval(interval)
          api<{ filings: FilingSummary[] }>(`/api/v1/companies/${companyId}/filings`)
            .then((response) => setFilings(response.filings))
            .catch(() => undefined)
        } else if (attempts >= 24) {
          setIngesting(false)
          setIngestMessage(
            "Ingestion is taking longer than usual. Refresh in a minute to check again.",
          )
          clearInterval(interval)
        }
      } catch {
        /* transient while the worker writes; keep polling */
      }
    }, 5000)
    return () => {
      cancelled = true
      clearInterval(interval)
    }
  }, [ingesting, companyId])

  async function startIngestion() {
    if (!companyId) return
    setIngesting(true)
    setIngestMessage(null)
    try {
      const data = await api<{ status: string; message: string }>(
        `/api/v1/companies/${companyId}/ingest`,
        { method: "POST" },
      )
      setIngestMessage(data.message)
      if (data.status === "already_ingested") setIngesting(false)
    } catch (err) {
      setIngestMessage(
        err instanceof Error ? err.message : "Could not start ingestion",
      )
      setIngesting(false)
    }
  }

  async function startResearch() {
    if (!companyId) return
    setStarting(true)
    setError(null)
    try {
      const analysis = await api<{ analysis_id: string }>("/api/v1/research", {
        method: "POST",
        body: JSON.stringify({
          company_id: companyId,
          as_of: asOf ? new Date(`${asOf}T23:59:59Z`).toISOString() : undefined,
        }),
      })
      router.push(`/debate/?id=${analysis.analysis_id}`)
    } catch (err) {
      setError(
        err instanceof Error
          ? `Could not start research: ${err.message}`
          : "Could not start research",
      )
      setStarting(false)
    }
  }

  async function createThesis(event: FormEvent) {
    event.preventDefault()
    if (!company || !thesisTitle.trim()) return
    setCreatingThesis(true)
    setError(null)
    const splitList = (value: string) =>
      value.split(",").map((item) => item.trim()).filter(Boolean)
    try {
      const created = await api<{ thesis_id: string }>("/api/v1/theses/", {
        method: "POST",
        body: JSON.stringify({
          company_id: company.id,
          title: thesisTitle.trim(),
          investment_horizon: thesisHorizon.trim() || undefined,
          assumptions: splitList(thesisAssumptions),
          catalysts: splitList(thesisCatalysts),
        }),
      })
      router.push(`/theses/detail/?id=${created.thesis_id}`)
    } catch (err) {
      setError(
        err instanceof Error
          ? `Could not create thesis: ${err.message}`
          : "Could not create thesis",
      )
      setCreatingThesis(false)
    }
  }

  async function addToWatchlist() {
    if (!companyId || !watchlistId) return
    setWatchlistMessage(null)
    try {
      await api(`/api/v1/monitoring/watchlists/${watchlistId}/companies`, {
        method: "POST",
        body: JSON.stringify({ company_id: companyId }),
      })
      setWatchlistMessage("Added to monitor. New filings will create alerts.")
    } catch (err) {
      setWatchlistMessage(err instanceof Error ? err.message : "Could not add to watchlist")
    }
  }

  const brief = fundamentals?.brief
  const series = fundamentals?.series ?? []
  const calculations = fundamentals?.ratios ?? []
  const computedRatios = calculations.filter((item) => item.result !== null)
  const unavailableRatios = calculations.filter((item) => item.result === null)

  return (
    <>
      <div className="flex flex-wrap items-center justify-between gap-3">
        <Link href="/discover/" className="nav-link">
          ← Discover
        </Link>
        <span className="mono text-[10px] uppercase tracking-[0.24em] text-white/25">
          Company intelligence
        </span>
      </div>

      {error && (
        <p className="mt-6 rounded-lg border border-white/20 bg-white/[0.04] px-4 py-3 text-sm text-white/70">
          {error}
        </p>
      )}

      {!company && !error && <div className="shimmer mt-8 h-56 rounded-xl" />}

      {company && (
        <>
          {/* Identity */}
          <div className="mt-8 flex flex-wrap items-center gap-3">
            <span className="tag">{company.ticker ?? "Unlisted"}</span>
            <span className="tag">{company.exchange ?? "No exchange"}</span>
            <span className="mono text-[11px] text-white/35">CIK {company.cik}</span>
          </div>
          <h1 className="display mt-4 text-4xl sm:text-6xl">{company.name}</h1>

          <div className="mt-10 grid gap-5 sm:grid-cols-3">
            {([
              ["Sector", company.sector],
              ["Industry", company.industry],
              ["Headquarters", company.hq],
            ] as const).map(([label, value]) => (
              <div key={label} className="card p-5">
                <p className="eyebrow mb-2">{label}</p>
                <p className="text-sm text-white/70">{value ?? "Not available"}</p>
              </div>
            ))}
          </div>

          {/* Tabs */}
          <div className="mt-12 flex gap-2 border-b border-white/10 pb-4">
            {TABS.map(([key, label]) => (
              <button
                key={key}
                onClick={() => setTab(key)}
                className={`btn !px-5 !py-2 ${tab === key ? "btn-solid" : "btn-ghost"}`}
              >
                {label}
              </button>
            ))}
          </div>

          {/* Overview */}
          {tab === "overview" && (
            <div className="mt-8 space-y-10">
              <div className="grid gap-8 lg:grid-cols-[1.45fr_1fr]">
                {/* Brief */}
                <section className="card card-glow corners p-7">
                  <div className="flex flex-wrap items-end justify-between gap-4">
                    <div>
                      <p className="eyebrow mb-2">Deterministic brief</p>
                      <h2 className="display text-3xl">What the filings say</h2>
                    </div>
                    <span className="tag">No AI narrative</span>
                  </div>

                  {!brief && <div className="shimmer mt-8 h-40 rounded-xl" />}
                  {brief && (
                    <>
                      <p className="mt-6 max-w-3xl text-sm leading-relaxed text-white/65">
                        {brief.headline}
                      </p>

                      {brief.observations.length > 0 && (
                        <div className="mt-7 grid gap-3 sm:grid-cols-2">
                          {brief.observations.map((observation) => (
                            <div
                              key={observation.label}
                              className="rounded-lg border border-white/10 bg-white/[0.02] p-4"
                            >
                              <div className="flex items-start gap-2.5">
                                <DirectionDot direction={observation.direction} />
                                <div className="min-w-0">
                                  <p className="mono text-[9px] uppercase tracking-[0.18em] text-white/30">
                                    {observation.label}
                                  </p>
                                  <p className="display mt-1.5 text-2xl">
                                    {observation.display}
                                  </p>
                                  <p className="mt-2 text-[11px] leading-relaxed text-white/40">
                                    {observation.detail}
                                  </p>
                                </div>
                              </div>
                            </div>
                          ))}
                        </div>
                      )}

                      {brief.watchpoints.length > 0 && (
                        <div className="mt-6 rounded-lg border border-white/10 p-4">
                          <p className="eyebrow mb-3">Watchpoints</p>
                          <ul className="space-y-1.5 text-xs leading-relaxed text-white/45">
                            {brief.watchpoints.map((watchpoint) => (
                              <li key={watchpoint} className="flex gap-2">
                                <span className="text-white/25">·</span>
                                {watchpoint}
                              </li>
                            ))}
                          </ul>
                        </div>
                      )}

                      <p className="mt-5 text-[10px] leading-relaxed text-white/25">
                        {brief.disclaimer}
                      </p>
                    </>
                  )}
                </section>

                {/* Side rail */}
                <div className="space-y-5">
                  <section className="card p-6">
                    <p className="eyebrow mb-4">Research actions</p>
                    <div className="flex flex-wrap items-end gap-3">
                      <button
                        className="btn btn-solid"
                        onClick={startResearch}
                        disabled={starting}
                      >
                        {starting ? "Starting…" : "Run AI debate"}
                      </button>
                      <label className="flex flex-col gap-1.5 text-[9px] uppercase tracking-[0.16em] text-white/30">
                        Historical cutoff
                        <input
                          type="date"
                          className="field !w-auto !py-2 !text-xs"
                          value={asOf}
                          onChange={(event) => setAsOf(event.target.value)}
                        />
                      </label>
                    </div>
                    <p className="mt-3 text-[11px] leading-relaxed text-white/35">
                      A cutoff excludes facts and filings published after that
                      date. Leave empty to use everything on file.
                    </p>
                  </section>

                  <section className="card p-6">
                    <p className="eyebrow mb-4">Coverage</p>
                    <div className="grid grid-cols-3 gap-3">
                      {[
                        ["Years", fundamentals?.coverage.annual_periods],
                        ["Facts", fundamentals?.coverage.facts],
                        ["Filings", fundamentals?.coverage.filings],
                      ].map(([label, value]) => (
                        <div key={String(label)} className="text-center">
                          <p className="display text-2xl">{value ?? "…"}</p>
                          <p className="mono mt-1 text-[9px] uppercase tracking-[0.16em] text-white/30">
                            {label}
                          </p>
                        </div>
                      ))}
                    </div>
                    {fundamentals?.brief.coverage.latest_period_end && (
                      <p className="mono mt-4 border-t border-white/10 pt-4 text-[10px] text-white/30">
                        Latest period {fundamentals.brief.coverage.latest_period_end}
                      </p>
                    )}
                    {fundamentals && fundamentals.coverage.facts === 0 && (
                      <div className="mt-4 border-t border-white/10 pt-4">
                        <button
                          className="btn btn-ghost w-full !py-2"
                          onClick={startIngestion}
                          disabled={ingesting}
                        >
                          {ingesting ? "Loading SEC data…" : "Load SEC data"}
                        </button>
                        <p className="mt-3 text-[11px] leading-relaxed text-white/35">
                          {ingestMessage ??
                            "Fetch EDGAR filings and XBRL facts now, without waiting for a worker."}
                        </p>
                        {company?.ingestion_status && (
                          <p className="mono mt-2 text-[9px] uppercase tracking-[0.14em] text-white/30">
                            SEC ingestion: {company.ingestion_status}
                          </p>
                        )}
                        {company?.ingestion_error && (
                          <p className="mt-2 break-words text-[10px] leading-relaxed text-white/40">
                            {company.ingestion_error}
                          </p>
                        )}
                      </div>
                    )}
                  </section>

                  <section className="card p-6">
                    <p className="eyebrow mb-3">Monitor</p>
                    {!getAccessToken() ? (
                      <p className="text-sm leading-relaxed text-white/45">
                        <Link
                          href="/auth/"
                          className="underline decoration-white/30 underline-offset-4"
                        >
                          Sign in
                        </Link>{" "}
                        to add this company to a watchlist.
                      </p>
                    ) : watchlists && watchlists.length > 0 ? (
                      <>
                        <select
                          className="field !py-2 !text-xs"
                          value={watchlistId}
                          onChange={(event) => setWatchlistId(event.target.value)}
                        >
                          {watchlists.map((watchlist) => (
                            <option key={watchlist.id} value={watchlist.id}>
                              {watchlist.name} ({watchlist.company_count})
                            </option>
                          ))}
                        </select>
                        <button
                          className="btn btn-ghost mt-3 w-full !py-2"
                          onClick={addToWatchlist}
                          disabled={!watchlistId}
                        >
                          Add to watchlist
                        </button>
                      </>
                    ) : (
                      <p className="text-sm leading-relaxed text-white/45">
                        <Link
                          href="/watchlists/"
                          className="underline decoration-white/30 underline-offset-4"
                        >
                          Create a watchlist
                        </Link>{" "}
                        to receive filing alerts.
                      </p>
                    )}
                    {watchlistMessage && (
                      <p className="mt-3 text-[11px] leading-relaxed text-white/40">
                        {watchlistMessage}
                      </p>
                    )}
                  </section>
                </div>
              </div>

              {/* Latest research and theses */}
              <div className="grid gap-8 lg:grid-cols-2">
                <section>
                  <div className="mb-4 flex items-end justify-between">
                    <h2 className="display text-2xl">Recent research</h2>
                    <Link href="/research/" className="nav-link">
                      All research →
                    </Link>
                  </div>
                  {!analyses && <div className="shimmer h-24 rounded-xl" />}
                  {analyses && analyses.length === 0 && (
                    <p className="text-sm text-white/40">
                      No debate has been run for this company yet.
                    </p>
                  )}
                  <ul className="space-y-2">
                    {(analyses ?? []).map((analysis) => (
                      <li key={analysis.analysis_id}>
                        <Link
                          href={`/debate/?id=${analysis.analysis_id}`}
                          className="table-row flex items-center justify-between gap-4 rounded-lg border border-white/10 px-4 py-3"
                        >
                          <div className="min-w-0">
                            <p className="text-sm text-white/70">
                              {analysis.verdict
                                ? `Verdict: ${analysis.verdict}`
                                : "In progress"}
                            </p>
                            <p className="mono mt-1 text-[10px] text-white/30">
                              {analysis.created_at
                                ? new Date(analysis.created_at).toLocaleString()
                                : ""}
                              {analysis.as_of ? ` · as of ${analysis.as_of.slice(0, 10)}` : ""}
                            </p>
                          </div>
                          <div className="flex shrink-0 items-center gap-3">
                            <span className="tag">{analysis.status}</span>
                            {analysis.overall_score !== null && (
                              <span className="display text-lg">{analysis.overall_score}</span>
                            )}
                          </div>
                        </Link>
                      </li>
                    ))}
                  </ul>
                </section>

                <section>
                  <div className="mb-4 flex items-end justify-between">
                    <h2 className="display text-2xl">Theses</h2>
                    <Link href="/theses/" className="nav-link">
                      All theses →
                    </Link>
                  </div>
                  {!theses && <div className="shimmer h-24 rounded-xl" />}
                  {theses && theses.length === 0 && (
                    <p className="text-sm text-white/40">
                      No thesis recorded for this company yet.
                    </p>
                  )}
                  <ul className="space-y-2">
                    {(theses ?? []).map((thesis) => (
                      <li key={thesis.thesis_id}>
                        <Link
                          href={`/theses/detail/?id=${thesis.thesis_id}`}
                          className="table-row flex items-center justify-between gap-3 rounded-lg border border-white/10 px-4 py-3"
                        >
                          <span className="truncate text-sm text-white/70">{thesis.title}</span>
                          <span className="mono shrink-0 text-[10px] text-white/30">
                            v{thesis.version_count}
                          </span>
                        </Link>
                      </li>
                    ))}
                  </ul>
                </section>
              </div>

              {/* Create thesis */}
              <section className="max-w-2xl">
                <div className="hairline mb-8" />
                <h2 className="display text-2xl">Create a thesis</h2>
                <p className="mt-2 text-sm text-white/45">
                  Record your interpretation of this company. The first version is
                  stored immediately; later edits append new versions.
                </p>
                <form onSubmit={createThesis} className="mt-5 space-y-3">
                  <input
                    className="field"
                    placeholder="Thesis title (e.g. Margin expansion is under-priced)"
                    value={thesisTitle}
                    onChange={(event) => setThesisTitle(event.target.value)}
                  />
                  <input
                    className="field"
                    placeholder="Investment horizon (optional, e.g. 12–24 months)"
                    value={thesisHorizon}
                    onChange={(event) => setThesisHorizon(event.target.value)}
                  />
                  <input
                    className="field"
                    placeholder="Assumptions, comma-separated (optional)"
                    value={thesisAssumptions}
                    onChange={(event) => setThesisAssumptions(event.target.value)}
                  />
                  <input
                    className="field"
                    placeholder="Catalysts, comma-separated (optional)"
                    value={thesisCatalysts}
                    onChange={(event) => setThesisCatalysts(event.target.value)}
                  />
                  <button
                    className="btn btn-ghost"
                    type="submit"
                    disabled={creatingThesis || !thesisTitle.trim()}
                  >
                    {creatingThesis ? "Creating…" : "Create thesis"}
                  </button>
                </form>
              </section>
            </div>
          )}

          {/* Financials */}
          {tab === "financials" && (
            <div className="mt-8 space-y-12">
              <section>
                <div className="mb-5 flex items-end justify-between">
                  <div>
                    <h2 className="display text-2xl">Annual fundamentals</h2>
                    <p className="mt-2 text-sm text-white/40">
                      Annual periods only, with overlapping XBRL tags resolved by
                      priority. Amounts are reported currency, not estimates.
                    </p>
                  </div>
                  <span className="tag">{series.length} periods</span>
                </div>
                {!fundamentals && <div className="shimmer h-32 rounded-xl" />}
                {fundamentals && series.length === 0 && (
                  <p className="text-sm text-white/45">
                    No annual facts have been ingested yet. Ingestion may still be
                    running, or this filer may use industry-specific tags.
                  </p>
                )}
                {series.length > 0 && (
                  <div className="overflow-x-auto rounded-xl border border-white/10">
                    <table className="w-full min-w-[760px] text-left text-sm">
                      <thead>
                        <tr className="border-b border-white/10 text-[10px] uppercase tracking-[0.2em] text-white/35">
                          <th className="px-4 py-4 font-medium">Period</th>
                          <th className="px-4 py-4 font-medium">Revenue</th>
                          <th className="px-4 py-4 font-medium">Gross margin</th>
                          <th className="px-4 py-4 font-medium">Op margin</th>
                          <th className="px-4 py-4 font-medium">Net margin</th>
                          <th className="px-4 py-4 font-medium">EPS</th>
                          <th className="px-4 py-4 font-medium">FCF</th>
                          <th className="px-4 py-4 font-medium">Debt/equity</th>
                        </tr>
                      </thead>
                      <tbody>
                        {series.map((item) => (
                          <tr key={item.period_end} className="table-row">
                            <td className="mono px-4 py-3 text-[11px] text-white/60">
                              FY{item.fiscal_year}
                              <span className="ml-2 text-white/25">{item.period_end}</span>
                            </td>
                            <td className="mono px-4 py-3">{money(item.revenue, item.unit)}</td>
                            <td className="mono px-4 py-3">{percent(item.gross_margin)}</td>
                            <td className="mono px-4 py-3">{percent(item.operating_margin)}</td>
                            <td className="mono px-4 py-3">{percent(item.net_margin)}</td>
                            <td className="mono px-4 py-3">{eps(item.eps)}</td>
                            <td className="mono px-4 py-3">{money(item.free_cash_flow, item.unit)}</td>
                            <td className="mono px-4 py-3">{ratio(item.debt_to_equity)}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </section>

              <RevenueBars series={series} />

              <section>
                <div className="mb-4 flex flex-wrap items-end justify-between gap-3">
                  <div>
                    <h2 className="display text-2xl">Computed ratios</h2>
                    <p className="mt-2 text-sm text-white/40">
                      Deterministic formulas over selected annual facts. Open a
                      card to inspect the exact inputs used.
                    </p>
                  </div>
                  <span className="tag">
                    {computedRatios.length} available · {unavailableRatios.length} unavailable
                  </span>
                </div>
                {!fundamentals && <div className="shimmer h-24 rounded-xl" />}
                <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
                  {calculations.map((item) => (
                    <div key={item.formula_id} className="card p-5">
                      <div className="flex items-start justify-between gap-3">
                        <p className="text-sm font-medium">{item.metric_name}</p>
                        <span className="mono text-[9px] text-white/25">{item.formula_id}</span>
                      </div>
                      <p className="display mt-3 text-2xl">{ratioDisplay(item)}</p>
                      {item.error_code && (
                        <p className="mono mt-1 text-[10px] uppercase tracking-[0.12em] text-white/30">
                          {item.error_code.replace(/_/g, " ")}
                        </p>
                      )}
                      <p className="mt-3 text-xs leading-relaxed text-white/35">
                        {item.formula_description}
                      </p>
                      {item.inputs_used && Object.keys(item.inputs_used).length > 0 && (
                        <details className="mt-3">
                          <summary className="cursor-pointer text-[10px] uppercase tracking-[0.16em] text-white/30">
                            Inputs
                          </summary>
                          <dl className="mt-2 space-y-1">
                            {Object.entries(item.inputs_used).map(([key, value]) => (
                              <div key={key} className="flex justify-between gap-3">
                                <dt className="mono text-[10px] text-white/30">{key}</dt>
                                <dd className="mono text-[10px] text-white/50">
                                  {String(value)}
                                </dd>
                              </div>
                            ))}
                          </dl>
                        </details>
                      )}
                    </div>
                  ))}
                </div>
                {unavailableRatios.length > 0 && brief && (
                  <div className="mt-6 rounded-lg border border-white/10 p-4">
                    <p className="eyebrow mb-3">Why some ratios are unavailable</p>
                    <ul className="space-y-1.5 text-xs leading-relaxed text-white/40">
                      {brief.unavailable_ratios.map((item) => (
                        <li key={item.formula_id}>
                          <span className="text-white/60">{item.metric_name}</span> — {item.reason}
                        </li>
                      ))}
                    </ul>
                  </div>
                )}
              </section>
            </div>
          )}

          {/* Filings */}
          {tab === "filings" && (
            <div className="mt-8">
              <div className="mb-4 flex items-end justify-between">
                <div>
                  <h2 className="display text-2xl">SEC filings</h2>
                  <p className="mt-2 text-sm text-white/40">
                    Filing metadata is ingested from EDGAR; source links open the
                    original document.
                  </p>
                </div>
                <span className="tag">{filings?.length ?? 0}</span>
              </div>
              {!filings && <div className="shimmer h-24 rounded-xl" />}
              {filings && filings.length === 0 && (
                <p className="text-sm text-white/45">
                  No filings ingested yet for this company.
                </p>
              )}
              {filings && filings.length > 0 && (
                <div className="overflow-x-auto rounded-xl border border-white/10">
                  <table className="w-full min-w-[680px] text-left text-sm">
                    <thead>
                      <tr className="border-b border-white/10 text-[10px] uppercase tracking-[0.2em] text-white/35">
                        <th className="px-5 py-4 font-medium">Form</th>
                        <th className="px-5 py-4 font-medium">Filed</th>
                        <th className="px-5 py-4 font-medium">Period</th>
                        <th className="px-5 py-4 font-medium">Accession</th>
                        <th className="px-5 py-4" />
                      </tr>
                    </thead>
                    <tbody>
                      {filings.map((filing) => (
                        <tr key={filing.id} className="table-row">
                          <td className="px-5 py-3 font-medium">{filing.form_type}</td>
                          <td className="mono px-5 py-3 text-[11px] text-white/45">
                            {filing.filing_date ?? "—"}
                          </td>
                          <td className="mono px-5 py-3 text-[11px] text-white/45">
                            {filing.period_of_report ?? "—"}
                          </td>
                          <td className="mono px-5 py-3 text-[11px] text-white/35">
                            {filing.accession_number}
                          </td>
                          <td className="px-5 py-3 text-right">
                            {filing.document_url && (
                              <a
                                href={filing.document_url}
                                target="_blank"
                                rel="noreferrer"
                                className="nav-link"
                              >
                                Source ↗
                              </a>
                            )}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </div>
          )}
        </>
      )}
    </>
  )
}

export default function CompanyPage() {
  return (
    <>
      <TopBar />
      <main className="shell py-16">
        <Suspense fallback={<div className="shimmer mt-8 h-56 rounded-xl" />}>
          <CompanyContent />
        </Suspense>
      </main>
    </>
  )
}
