"use client"

import Link from "next/link"
import { useSearchParams } from "next/navigation"
import { Suspense, useEffect, useState } from "react"

import TopBar from "../../../components/TopBar"
import { FinancialFact, api } from "../../../lib/api"

function FinancialsContent() {
  const searchParams = useSearchParams()
  const companyId = searchParams.get("id")
  const [period, setPeriod] = useState<"annual" | "quarterly">("annual")
  const [facts, setFacts] = useState<FinancialFact[] | null>(null)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    if (!companyId) return
    setFacts(null)
    api<{ facts: FinancialFact[]; total: number }>(
      `/api/v1/companies/${companyId}/financials?period_type=${period}`,
    )
      .then((data) => setFacts(data.facts))
      .catch((err) =>
        setError(err instanceof Error ? err.message : "Failed to load financials"),
      )
  }, [companyId, period])

  return (
    <>
      <Link href={`/companies/?id=${companyId ?? ""}`} className="nav-link">
        ← Company
      </Link>
      <h1 className="display mt-6 text-4xl sm:text-6xl">Financial facts</h1>

      <div className="mt-8 flex gap-2">
        {(["annual", "quarterly"] as const).map((option) => (
          <button
            key={option}
            onClick={() => setPeriod(option)}
            className={`btn !px-5 !py-2 ${period === option ? "btn-solid" : "btn-ghost"}`}
          >
            {option}
          </button>
        ))}
      </div>

      {error && (
        <p className="mt-8 rounded-lg border border-white/20 bg-white/[0.04] px-4 py-3 text-sm text-white/70">
          {error}
        </p>
      )}

      {!facts && !error && (
        <div className="mt-8 space-y-3">
          {[0, 1, 2, 3].map((index) => (
            <div key={index} className="shimmer h-12 rounded-lg" />
          ))}
        </div>
      )}

      {facts && facts.length === 0 && (
        <p className="mt-8 text-sm text-white/45">
          No {period} facts ingested yet. Run ingestion from the company page.
        </p>
      )}

      {facts && facts.length > 0 && (
        <div className="mt-8 overflow-hidden rounded-xl border border-white/10">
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
                  <td className="mono px-5 py-3 text-white/35">{fact.unit ?? "—"}</td>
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
    </>
  )
}

export default function FinancialsPage() {
  return (
    <>
      <TopBar />
      <main className="shell py-16">
        <Suspense fallback={<div className="shimmer mt-8 h-48 rounded-xl" />}>
          <FinancialsContent />
        </Suspense>
      </main>
    </>
  )
}
