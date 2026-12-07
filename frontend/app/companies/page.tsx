"use client"

import Link from "next/link"
import { useRouter, useSearchParams } from "next/navigation"
import { FormEvent, Suspense, useEffect, useState } from "react"

import TopBar from "../../components/TopBar"
import { CompanyProfile, api } from "../../lib/api"

function CompanyContent() {
  const searchParams = useSearchParams()
  const companyId = searchParams.get("id")
  const router = useRouter()
  const [company, setCompany] = useState<CompanyProfile | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [starting, setStarting] = useState(false)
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
    api<CompanyProfile>(`/api/v1/companies/${companyId}`)
      .then(setCompany)
      .catch((err) =>
        setError(err instanceof Error ? err.message : "Failed to load company"),
      )
  }, [companyId])

  async function createThesis(event: FormEvent) {
    event.preventDefault()
    if (!company || !thesisTitle.trim()) return
    setCreatingThesis(true)
    setError(null)
    const splitList = (value: string) =>
      value
        .split(",")
        .map((item) => item.trim())
        .filter(Boolean)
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

  async function startResearch() {
    if (!companyId) return
    setStarting(true)
    setError(null)
    try {
      const analysis = await api<{ analysis_id: string }>("/api/v1/research", {
        method: "POST",
        body: JSON.stringify({ company_id: companyId }),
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
          <p className="eyebrow mt-8 mb-3">
            {company.ticker ?? "Unlisted"} · {company.exchange ?? "—"}
          </p>
          <h1 className="display text-4xl sm:text-6xl">{company.name}</h1>
          <p className="mono mt-3 text-[11px] text-white/35">CIK {company.cik}</p>

          <div className="mt-10 grid gap-5 sm:grid-cols-3">
            {[
              ["Sector", company.sector],
              ["Industry", company.industry],
              ["Headquarters", company.hq],
            ].map(([label, value]) => (
              <div key={label} className="card p-5">
                <p className="eyebrow mb-2">{label}</p>
                <p className="text-sm text-white/70">{value ?? "Not available"}</p>
              </div>
            ))}
          </div>

          <div className="mt-10 flex flex-wrap gap-3">
            <Link
              href={`/companies/financials/?id=${company.id}`}
              className="btn btn-ghost"
            >
              Financials
            </Link>
            <Link
              href={`/companies/filings/?id=${company.id}`}
              className="btn btn-ghost"
            >
              Filings
            </Link>
            <button
              className="btn btn-solid"
              onClick={startResearch}
              disabled={starting}
            >
              {starting ? "Starting debate…" : "Run AI debate"}
            </button>
          </div>

          {/* Create a thesis from this company */}
          <div className="mt-14 max-w-2xl">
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
          </div>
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
