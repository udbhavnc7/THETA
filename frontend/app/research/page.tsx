"use client"

import Link from "next/link"
import { useEffect, useState } from "react"

import TopBar from "../../components/TopBar"
import { api } from "../../lib/api"

type AnalysisSummary = {
  analysis_id: string
  company_id: string
  company_name: string | null
  cik: string | null
  status: string
  verdict: string | null
  overall_score: number | null
  error_message: string | null
  created_at: string | null
}

export default function ResearchPage() {
  const [analyses, setAnalyses] = useState<AnalysisSummary[] | null>(null)
  const [status, setStatus] = useState("")
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    const suffix = status ? `?status=${encodeURIComponent(status)}` : ""
    setAnalyses(null)
    api<{ analyses: AnalysisSummary[] }>(`/api/v1/research/${suffix}`)
      .then((data) => setAnalyses(data.analyses))
      .catch((err) =>
        setError(err instanceof Error ? err.message : "Failed to load research"),
      )
  }, [status])

  return (
    <>
      <TopBar />
      <main className="shell py-16">
        <p className="eyebrow mb-3">Research</p>
        <h1 className="display text-4xl sm:text-6xl">Debate history</h1>
        <p className="mt-4 max-w-xl text-sm leading-relaxed text-white/45">
          Every research run of the Bull/Bear committee, with the judge&apos;s
          final verdict and score.
        </p>

        <div className="mt-8 flex flex-wrap gap-2">
          {["", "queued", "running", "completed", "failed"].map((option) => (
            <button
              key={option || "all"}
              onClick={() => setStatus(option)}
              className={`btn !px-5 !py-2 ${status === option ? "btn-solid" : "btn-ghost"}`}
            >
              {option || "all"}
            </button>
          ))}
        </div>

        {error && (
          <p className="mt-8 rounded-lg border border-white/20 bg-white/[0.04] px-4 py-3 text-sm text-white/70">
            {error}
          </p>
        )}

        {!analyses && !error && (
          <div className="mt-8 space-y-3">
            {[0, 1, 2, 3].map((index) => (
              <div key={index} className="shimmer h-14 rounded-lg" />
            ))}
          </div>
        )}

        {analyses && analyses.length === 0 && (
          <p className="mt-8 text-sm text-white/45">
            No analyses with this status.
          </p>
        )}

        {analyses && analyses.length > 0 && (
          <div className="mt-8 overflow-hidden rounded-xl border border-white/10">
            <table className="w-full text-left text-sm">
              <thead>
                <tr className="border-b border-white/10 text-[10px] uppercase tracking-[0.2em] text-white/35">
                  <th className="px-5 py-4 font-medium">Company</th>
                  <th className="px-5 py-4 font-medium">Status</th>
                  <th className="px-5 py-4 font-medium">Verdict</th>
                  <th className="px-5 py-4 font-medium">Score</th>
                  <th className="px-5 py-4 font-medium">Created</th>
                  <th className="px-5 py-4" />
                </tr>
              </thead>
              <tbody>
                {analyses.map((analysis) => (
                  <tr key={analysis.analysis_id} className="table-row">
                    <td className="px-5 py-3">
                      <Link
                        href={`/companies/?id=${analysis.company_id}`}
                        className="font-medium hover:underline"
                      >
                        {analysis.company_name ?? analysis.company_id}
                      </Link>
                      {analysis.cik && (
                        <p className="mono mt-1 text-[10px] text-white/30">
                          CIK {analysis.cik}
                        </p>
                      )}
                    </td>
                    <td className="px-5 py-3">
                      <span className="tag">{analysis.status}</span>
                    </td>
                    <td className="px-5 py-3 text-white/60">
                      {analysis.verdict ?? "—"}
                    </td>
                    <td className="mono px-5 py-3">
                      {analysis.overall_score ?? "—"}
                    </td>
                    <td className="mono px-5 py-3 text-[11px] text-white/35">
                      {analysis.created_at
                        ? new Date(analysis.created_at).toLocaleString()
                        : "—"}
                    </td>
                    <td className="px-5 py-3 text-right">
                      <Link
                        href={`/debate/?id=${analysis.analysis_id}`}
                        className="nav-link"
                      >
                        Open →
                      </Link>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </main>
    </>
  )
}
