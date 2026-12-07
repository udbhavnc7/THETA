"use client"

import Link from "next/link"
import { useRouter, useSearchParams } from "next/navigation"
import { FormEvent, Suspense, useEffect, useState } from "react"

import TopBar from "../../components/TopBar"
import {
  CalculationResult,
  CompanyProfile,
  FilingSummary,
  FinancialFact,
  api,
} from "../../lib/api"

type Tab = "overview" | "financials" | "filings"

const TABS: [Tab, string][] = [
  ["overview", "Overview"],
  ["financials", "Financials"],
  ["filings", "Filings"],
]

function CompanyContent() {
  const searchParams = useSearchParams()
  const companyId = searchParams.get("id")
  const router = useRouter()

  const [company, setCompany] = useState<CompanyProfile | null>(null)
  const [facts, setFacts] = useState<FinancialFact[] | null>(null)
  const [calculations, setCalculations] = useState<CalculationResult[] | null>(null)
  const [filings, setFilings] = useState<FilingSummary[] | null>(null)
  const [tab, setTab] = useState<Tab>("overview")
  const [error, setError] = useState<string | null>(null)

  const [starting, setStarting] = useState(false)
  const [asOf, setAsOf] = useState("")

  const [thesisTitle, setThesisTitle] = useState("")
  const [thesisHorizon, setThesisHorizon] = useState("")
  const [thesisAssumptions, setThesisAssumptions] = useState("")
  const [thesisCatalysts, setThesisCatalysts] = useState("")
  const [creatingThesis, setCreatingThesis] = useState(false)

  useEffect(() => {
    if (!companyId) {
      setError("No company selected.")
      return
    }
    setCompany(null)
    setFacts(null)
    setCalculations(null)
    setFilings(null)
    setError(null)

    api<CompanyProfile>(`/api/v1/companies/${companyId}`)
      .then(setCompany)
      .catch((err) =>
        setError(err instanceof Error ? err.message : "Failed to load company"),
      )
    api<{ facts: FinancialFact[] }>(
      `/api/v1/companies/${companyId}/financials?period_type=annual`,
    )
      .then((data) => setFacts(data.facts))
      .catch(() => setFacts([]))
    api<{ calculations: CalculationResult[] }>(
      `/api/v1/companies/${companyId}/calculations`,
    )
      .then((data) => setCalculations(data.calculations))
      .catch(() => setCalculations([]))
    api<{ filings: FilingSummary[] }>(`/api/v1/companies/${companyId}/filings`)
      .then((data) => setFilings(data.filings))
      .catch(() => setFilings([]))
  }, [companyId])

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

  const computedRatios = (calculations ?? []).filter((item) => item.result !== null)
  const unavailableRatios = (calculations ?? []).filter((item) => item.result === null)

  return (
    <>
      <Link href="/discover/" className="nav-link">
        ← Discover
      </Link>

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

          {/* Actions */}
          <div className="card card-glow corners mt-10 p-6">
            <p className="eyebrow mb-5">Research actions</p>
            <div className="flex flex-wrap items-end gap-4">
              <button
                className="btn btn-solid"
                onClick={startResearch}
                disabled={starting}
              >
                {starting ? "Starting debate…" : "Run AI debate"}
              </button>
              <label className="flex flex-col gap-2 text-[10px] uppercase tracking-[0.2em] text-white/35">
                Historical cutoff (optional)
                <input
                  type="date"
                  className="field !w-auto !py-2 !text-xs"
                  value={asOf}
                  onChange={(event) => setAsOf(event.target.value)}
                />
              </label>
            </div>
            <p className="mt-4 max-w-xl text-xs leading-relaxed text-white/35">
              With a cutoff, the snapshot only includes facts and filings
              publicly available by that date (historical replay). Leave it
              empty to research with everything on file.
            </p>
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
            <div className="mt-8 grid gap-8 lg:grid-cols-2">
              <section>
                <h2 className="display text-2xl">What THETA has on file</h2>
                <p className="mt-3 text-sm leading-relaxed text-white/45">
                  This company is identified in EDGAR by CIK{" "}
                  <span className="mono text-white/70">{company.cik}</span>
                  {company.ticker ? ` and trades as ${company.ticker}` : ""}
                  {company.exchange ? ` on ${company.exchange}` : ""}. Everything
                  below comes from SEC filings and the deterministic pipeline —
                  nothing is fabricated.
                </p>
                <div className="mt-6 grid grid-cols-3 gap-3">
                  {([
                    ["Facts", facts?.length],
                    ["Filings", filings?.length],
                    ["Ratios", computedRatios.length],
                  ] as const).map(([label, value]) => (
                    <div key={label} className="card p-4 text-center">
                      <p className="display text-2xl">{value ?? "…"}</p>
                      <p className="eyebrow mt-2">{label}</p>
                    </div>
                  ))}
                </div>
                <div className="mt-6 flex flex-wrap gap-3">
                  <Link href="/discover/" className="btn btn-ghost">
                    Another company
                  </Link>
                  <Link href="/theses/" className="btn btn-ghost">
                    All theses
                  </Link>
                </div>
              </section>

              <section>
                <h2 className="display text-2xl">Create a thesis</h2>
                <p className="mt-3 text-sm text-white/45">
                  Record your interpretation of this company. The first version
                  is stored immediately; later edits append new versions.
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
                <div className="mb-4 flex items-end justify-between">
                  <h2 className="display text-2xl">Financial facts</h2>
                  <span className="tag">{facts?.length ?? 0} annual</span>
                </div>
                {!facts && <div className="shimmer h-24 rounded-xl" />}
                {facts && facts.length === 0 && (
                  <p className="text-sm text-white/45">
                    No annual facts ingested yet.
                  </p>
                )}
                {facts && facts.length > 0 && (
                  <div className="overflow-hidden rounded-xl border border-white/10">
                    <table className="w-full text-left text-sm">
                      <thead>
                        <tr className="border-b border-white/10 text-[10px] uppercase tracking-[0.2em] text-white/35">
                          <th className="px-5 py-4 font-medium">Metric</th>
                          <th className="px-5 py-4 font-medium">Value</th>
                          <th className="px-5 py-4 font-medium">Unit</th>
                          <th className="px-5 py-4 font-medium">Period</th>
                        </tr>
                      </thead>
                      <tbody>
                        {facts.map((fact, index) => (
                          <tr key={`${fact.xbrl_tag}-${index}`} className="table-row">
                            <td className="px-5 py-3">{fact.metric_name}</td>
                            <td className="mono px-5 py-3">
                              {fact.value !== null
                                ? fact.value.toLocaleString(undefined, {
                                    maximumFractionDigits: 2,
                                  })
                                : "—"}
                            </td>
                            <td className="mono px-5 py-3 text-white/35">
                              {fact.unit ?? "—"}
                            </td>
                            <td className="mono px-5 py-3 text-[11px] text-white/35">
                              {fact.period_end ?? "—"}
                              {fact.fiscal_year ? ` · FY${fact.fiscal_year}` : ""}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </section>

              <section>
                <div className="mb-4 flex items-end justify-between">
                  <h2 className="display text-2xl">Computed ratios</h2>
                  <span className="tag">
                    {computedRatios.length} available · {unavailableRatios.length} unavailable
                  </span>
                </div>
                {!calculations && <div className="shimmer h-24 rounded-xl" />}
                <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
                  {(calculations ?? []).map((ratio) => (
                    <div key={ratio.formula_id} className="card p-5">
                      <div className="flex items-start justify-between gap-3">
                        <p className="text-sm font-medium">{ratio.metric_name}</p>
                        <span className="mono text-[10px] text-white/30">
                          {ratio.formula_id}
                        </span>
                      </div>
                      <p className="display mt-3 text-2xl">
                        {ratio.result !== null
                          ? `${ratio.result.toLocaleString(undefined, {
                              maximumFractionDigits: 2,
                            })}${ratio.unit ? ` ${ratio.unit}` : ""}`
                          : "Unavailable"}
                      </p>
                      {ratio.error_code && (
                        <p className="mono mt-1 text-[10px] text-white/35">
                          {ratio.error_code}
                        </p>
                      )}
                      <p className="mt-3 text-xs leading-relaxed text-white/35">
                        {ratio.formula_description}
                      </p>
                    </div>
                  ))}
                </div>
              </section>
            </div>
          )}

          {/* Filings */}
          {tab === "filings" && (
            <div className="mt-8">
              <div className="mb-4 flex items-end justify-between">
                <h2 className="display text-2xl">SEC filings</h2>
                <span className="tag">{filings?.length ?? 0}</span>
              </div>
              {!filings && <div className="shimmer h-24 rounded-xl" />}
              {filings && filings.length === 0 && (
                <p className="text-sm text-white/45">
                  No filings ingested yet for this company.
                </p>
              )}
              {filings && filings.length > 0 && (
                <div className="overflow-hidden rounded-xl border border-white/10">
                  <table className="w-full text-left text-sm">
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
