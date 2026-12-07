"use client"

import Link from "next/link"
import { useSearchParams } from "next/navigation"
import { Suspense, useEffect, useState } from "react"

import TopBar from "../../components/TopBar"
import { API_BASE, AnalysisStatus, api } from "../../lib/api"

const ACTIVE_STATUSES = new Set(["queued", "running", "draft", "pending"])

type StreamEvent = {
  type: "status" | "complete" | "error"
  analysis_id: string
  status: string
  claim_count: number
  verdict: string | null
  overall_score: number | null
  error_message: string | null
}

function DebateContent() {
  const searchParams = useSearchParams()
  const analysisId = searchParams.get("id")
  const [analysis, setAnalysis] = useState<AnalysisStatus | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [transport, setTransport] = useState<"stream" | "poll" | null>(null)

  useEffect(() => {
    if (!analysisId) return
    let timer: ReturnType<typeof setTimeout> | undefined
    let source: EventSource | undefined
    let cancelled = false
    let polling = false

    async function fetchFull(): Promise<AnalysisStatus | null> {
      try {
        const data = await api<AnalysisStatus>(`/api/v1/research/${analysisId}`)
        if (!cancelled) {
          setAnalysis(data)
          setError(null)
        }
        return data
      } catch (err) {
        if (!cancelled) {
          setError(err instanceof Error ? err.message : "Failed to load analysis")
        }
        return null
      }
    }

    function startPolling() {
      if (polling || cancelled) return
      polling = true
      setTransport("poll")

      const poll = async () => {
        const data = await fetchFull()
        if (cancelled) return
        if (data && ACTIVE_STATUSES.has(data.status)) {
          timer = setTimeout(poll, 4000)
        }
      }
      poll()
    }

    function startStream() {
      try {
        source = new EventSource(
          `${API_BASE}/api/v1/research/${analysisId}/stream`,
        )
      } catch {
        startPolling()
        return
      }
      setTransport("stream")

      source.onmessage = (event) => {
        let payload: StreamEvent
        try {
          payload = JSON.parse(event.data) as StreamEvent
        } catch {
          return
        }
        setAnalysis((previous) =>
          previous
            ? {
                ...previous,
                status: payload.status ?? previous.status,
                claim_count: payload.claim_count ?? previous.claim_count,
                verdict: payload.verdict ?? previous.verdict,
                overall_score: payload.overall_score ?? previous.overall_score,
                error_message: payload.error_message ?? previous.error_message,
              }
            : previous,
        )
        if (payload.type === "complete" || payload.type === "error") {
          source?.close()
          fetchFull()
        }
      }

      source.onerror = () => {
        source?.close()
        if (!polling) startPolling()
      }
    }

    fetchFull().then((data) => {
      if (cancelled || !data || !ACTIVE_STATUSES.has(data.status)) return
      startStream()
    })

    return () => {
      cancelled = true
      source?.close()
      if (timer) clearTimeout(timer)
    }
  }, [analysisId])

  const finished =
    analysis?.status === "completed" || analysis?.status === "failed"

  return (
    <>
      <Link
        href={analysis ? `/companies/?id=${analysis.company_id}` : "/discover/"}
        className="nav-link"
      >
        ← Company
      </Link>

      <div className="mt-6 flex flex-wrap items-center gap-3">
        <p className="eyebrow">Research committee</p>
        {analysis && <span className="tag">{analysis.status}</span>}
        {!finished && analysis && (
          <span className="mono animate-pulse text-[10px] text-white/35">
            live{transport ? ` · ${transport === "stream" ? "sse" : "poll"}` : ""}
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
                      <td colSpan={4} className="px-5 py-6 text-sm text-white/35">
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
    </>
  )
}

export default function DebatePage() {
  return (
    <>
      <TopBar />
      <main className="shell py-16">
        <Suspense fallback={<div className="shimmer mt-8 h-48 rounded-xl" />}>
          <DebateContent />
        </Suspense>
      </main>
    </>
  )
}
