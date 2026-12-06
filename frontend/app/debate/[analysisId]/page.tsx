"use client"

import Link from "next/link"
import { useParams } from "next/navigation"
import { useEffect, useState } from "react"

import TopBar from "../../../components/TopBar"
import { AnalysisStatus, api } from "../../../lib/api"

const ACTIVE_STATUSES = new Set(["queued", "running", "draft", "pending"])

export default function DebatePage() {
  const params = useParams<{ analysisId: string }>()
  const analysisId = params?.analysisId
  const [analysis, setAnalysis] = useState<AnalysisStatus | null>(null)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    if (!analysisId) return
    let timer: ReturnType<typeof setTimeout> | undefined
    let cancelled = false

    async function poll() {
      try {
        const data = await api<AnalysisStatus>(
          `/api/v1/research/${analysisId}`,
        )
        if (cancelled) return
        setAnalysis(data)
        setError(null)
        if (ACTIVE_STATUSES.has(data.status)) {
          timer = setTimeout(poll, 4000)
        }
      } catch (err) {
        if (cancelled) return
        setError(err instanceof Error ? err.message : "Failed to load analysis")
        timer = setTimeout(poll, 6000)
      }
    }

    poll()
    return () => {
      cancelled = true
      if (timer) clearTimeout(timer)
    }
  }, [analysisId])

  const finished =
    analysis?.status === "completed" || analysis?.status === "failed"

  return (
    <>
      <TopBar />
      <main className="shell py-16">
        <Link
          href={analysis ? `/companies/${analysis.company_id}` : "/discover"}
          className="nav-link"
        >
          ← Company
        </Link>

        <div className="mt-6 flex flex-wrap items-center gap-3">
          <p className="eyebrow">Research committee</p>
          {analysis && <span className="tag">{analysis.status}</span>}
          {!finished && analysis && (
            <span className="mono animate-pulse text-[10px] text-white/35">
              live
            </span>
          )}
        </div>
        <h1 className="display mt-3 text-4xl sm:text-6xl">AI debate</h1>

        {error && (
          <p className="mt-6 rounded-lg border border-white/20 bg-white/[0.04] px-4 py-3 text-sm text-white/70">
            {error}
          </p>
        )}

        {!analysis && !error && (
          <div className="mt-8 space-y-3">
            {[0, 1, 2].map((index) => (
              <div key={index} className="shimmer h-16 rounded-xl" />
            ))}
          </div>
        )}

        {analysis && (
          <>
            <div className="mt-10 grid gap-5 sm:grid-cols-4">
              {[
                ["Claims", analysis.claim_count],
                ["Messages", analysis.debate_message_count],
                ["Verdict", analysis.verdict ?? "—"],
                ["Score", analysis.overall_score ?? "—"],
              ].map(([label, value]) => (
                <div key={label} className="card p-5">
                  <p className="eyebrow mb-2">{label}</p>
                  <p className="display text-2xl">{value}</p>
                </div>
              ))}
            </div>

            {analysis.status === "failed" && analysis.error_message && (
              <p className="mt-8 rounded-lg border border-white/20 bg-white/[0.04] px-4 py-3 text-sm text-white/70">
                {analysis.error_message}
              </p>
            )}

            {analysis.key_findings.length > 0 && (
              <div className="mt-10">
                <h2 className="display text-2xl">Key findings</h2>
                <ul className="mt-4 space-y-2 text-sm text-white/60">
                  {analysis.key_findings.map((finding) => (
                    <li key={finding} className="card p-4">
                      {finding}
                    </li>
                  ))}
                </ul>
              </div>
            )}

            <div className="mt-10">
              <h2 className="display text-2xl">Agent runs</h2>
              <div className="mt-4 overflow-hidden rounded-xl border border-white/10">
                <table className="w-full text-left text-sm">
                  <thead>
                    <tr className="border-b border-white/10 text-[10px] uppercase tracking-[0.2em] text-white/35">
                      <th className="px-5 py-4 font-medium">Agent</th>
                      <th className="px-5 py-4 font-medium">Status</th>
                      <th className="px-5 py-4 font-medium">Started</th>
                      <th className="px-5 py-4 font-medium">Completed</th>
                    </tr>
                  </thead>
                  <tbody>
                    {analysis.agent_runs.length === 0 && (
                      <tr>
                        <td
                          colSpan={4}
                          className="px-5 py-6 text-sm text-white/35"
                        >
                          No agent runs recorded yet.
                        </td>
                      </tr>
                    )}
                    {analysis.agent_runs.map((run) => (
                      <tr key={run.id} className="table-row">
                        <td className="px-5 py-3 font-medium">
                          {run.agent_name ?? run.agent_type}
                        </td>
                        <td className="px-5 py-3">
                          <span className="tag">{run.status}</span>
                        </td>
                        <td className="mono px-5 py-3 text-[11px] text-white/35">
                          {run.started_at
                            ? new Date(run.started_at).toLocaleTimeString()
                            : "—"}
                        </td>
                        <td className="mono px-5 py-3 text-[11px] text-white/35">
                          {run.completed_at
                            ? new Date(run.completed_at).toLocaleTimeString()
                            : "—"}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>

            {analysis.disclaimer_text && (
              <p className="mt-10 max-w-2xl text-xs leading-relaxed text-white/30">
                {analysis.disclaimer_text}
              </p>
            )}
          </>
        )}
      </main>
    </>
  )
}
