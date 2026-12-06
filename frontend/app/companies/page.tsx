"use client"

import Link from "next/link"
import { useRouter, useSearchParams } from "next/navigation"
import { Suspense, useEffect, useState } from "react"

import TopBar from "../../components/TopBar"
import { CompanyProfile, api } from "../../lib/api"

function CompanyContent() {
  const searchParams = useSearchParams()
  const companyId = searchParams.get("id")
  const router = useRouter()
  const [company, setCompany] = useState<CompanyProfile | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [starting, setStarting] = useState(false)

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
