"use client"

import Link from "next/link"
import { useEffect, useState } from "react"

import TopBar from "../../components/TopBar"
import { api, getAccessToken } from "../../lib/api"

type AnalysisSummary = {
  analysis_id: string
  company_id: string
  company_name: string | null
  status: string
  verdict: string | null
  overall_score: number | null
  created_at: string | null
}

type ThesisSummary = {
  thesis_id: string
  title: string
  status: string
  version_count: number
}

type Alert = {
  id: string
  type: string
  title: string
}

export default function DashboardPage() {
  const [analyses, setAnalyses] = useState<AnalysisSummary[] | null>(null)
  const [theses, setTheses] = useState<ThesisSummary[] | null>(null)
  const [alerts, setAlerts] = useState<Alert[] | null>(null)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    api<{ analyses: AnalysisSummary[] }>("/api/v1/research/")
      .then((data) => setAnalyses(data.analyses))
      .catch((err) =>
        setError(err instanceof Error ? err.message : "Failed to load dashboard"),
      )
    api<{ theses: ThesisSummary[] }>("/api/v1/theses")
      .then((data) => setTheses(data.theses))
      .catch(() => setTheses([]))
    if (getAccessToken()) {
      api<{ alerts: Alert[] }>("/api/v1/monitoring/alerts")
        .then((data) => setAlerts(data.alerts))
        .catch(() => setAlerts([]))
    }
  }, [])

  return (
    <>
      <TopBar />
      <main className="shell py-16">
        <div className="flex flex-wrap items-center gap-3">
          <span className="status-dot" />
          <span className="mono text-[10px] uppercase tracking-[0.3em] text-white/40">
            System online · Evidence first
          </span>
        </div>
        <h1 className="display mt-5 text-4xl sm:text-6xl">Dashboard</h1>
        <p className="mt-4 max-w-xl text-sm leading-relaxed text-white/45">
          Recent research, active theses and alerts in one place.
        </p>

        {error && (
          <p className="mt-8 rounded-lg border border-white/20 bg-white/[0.04] px-4 py-3 text-sm text-white/70">
            {error}
          </p>
        )}

        <div className="mt-12 grid gap-5 lg:grid-cols-3">
          {/* Recent research */}
          <section className="card card-glow corners p-6 lg:col-span-2">
            <div className="flex items-center justify-between">
              <h2 className="eyebrow">Recent research</h2>
              <Link href="/research/" className="nav-link">
                View all →
              </Link>
            </div>
            {!analyses && <div className="shimmer mt-5 h-20 rounded-lg" />}
            {analyses && analyses.length === 0 && (
              <p className="mt-5 text-sm text-white/40">
                No analyses yet. Open a company and run the AI debate.
              </p>
            )}
            <ul className="mt-4 space-y-3">
              {(analyses ?? []).slice(0, 4).map((analysis) => (
                <li key={analysis.analysis_id}>
                  <Link
                    href={`/debate/?id=${analysis.analysis_id}`}
                    className="table-row flex items-center justify-between gap-4 rounded-lg px-3 py-3"
                  >
                    <div className="min-w-0">
                      <p className="truncate text-sm font-medium">
                        {analysis.company_name ?? analysis.company_id}
                      </p>
                      <p className="mono mt-1 text-[10px] text-white/30">
                        {analysis.created_at
                          ? new Date(analysis.created_at).toLocaleString()
                          : ""}
                      </p>
                    </div>
                    <div className="flex shrink-0 items-center gap-3">
                      <span className="tag">{analysis.status}</span>
                      {analysis.overall_score !== null && (
                        <span className="display text-lg">
                          {analysis.overall_score}
                        </span>
                      )}
                    </div>
                  </Link>
                </li>
              ))}
            </ul>
          </section>

          {/* Side column */}
          <div className="space-y-5">
            <section className="card p-6">
              <div className="flex items-center justify-between">
                <h2 className="eyebrow">Theses</h2>
                <Link href="/theses/" className="nav-link">
                  Open →
                </Link>
              </div>
              {!theses && <div className="shimmer mt-4 h-14 rounded-lg" />}
              {theses && theses.length === 0 && (
                <p className="mt-4 text-sm text-white/40">No theses yet.</p>
              )}
              <ul className="mt-3 space-y-2">
                {(theses ?? []).slice(0, 4).map((thesis) => (
                  <li key={thesis.thesis_id}>
                    <Link
                      href={`/theses/detail/?id=${thesis.thesis_id}`}
                      className="flex items-center justify-between gap-3 rounded-md px-2 py-2 text-sm text-white/70 transition-colors hover:bg-white/[0.04] hover:text-white"
                    >
                      <span className="truncate">{thesis.title}</span>
                      <span className="mono shrink-0 text-[10px] text-white/30">
                        v{thesis.version_count}
                      </span>
                    </Link>
                  </li>
                ))}
              </ul>
            </section>

            <section className="card p-6">
              <div className="flex items-center justify-between">
                <h2 className="eyebrow">Alerts</h2>
                <Link href="/watchlists/" className="nav-link">
                  Monitor →
                </Link>
              </div>
              {alerts === null && getAccessToken() && (
                <div className="shimmer mt-4 h-14 rounded-lg" />
              )}
              {alerts === null && !getAccessToken() && (
                <p className="mt-4 text-sm text-white/40">
                  <Link href="/auth/" className="underline decoration-white/30 underline-offset-4">
                    Sign in
                  </Link>{" "}
                  to see your alerts.
                </p>
              )}
              {alerts && alerts.length === 0 && (
                <p className="mt-4 text-sm text-white/40">No unread alerts.</p>
              )}
              <ul className="mt-3 space-y-2">
                {(alerts ?? []).slice(0, 4).map((alert) => (
                  <li key={alert.id} className="flex items-center gap-3 text-sm text-white/60">
                    <span className="status-dot shrink-0" />
                    <span className="truncate">{alert.title}</span>
                  </li>
                ))}
              </ul>
            </section>
          </div>
        </div>

        {/* Quick actions */}
        <div className="mt-12 grid gap-5 sm:grid-cols-3">
          {[
            ["Discover", "/discover/", "Search EDGAR and resolve a company."],
            ["Evaluate", "/evaluation/", "Replay analyses against expected verdicts."],
            ["Settings", "/settings/", "Account, system status and links."],
          ].map(([title, href, body]) => (
            <Link key={href} href={href} className="card card-glow p-6">
              <p className="eyebrow mb-8">{title}</p>
              <p className="text-sm text-white/45">{body}</p>
              <span className="mt-4 block text-white/30">→</span>
            </Link>
          ))}
        </div>
      </main>

      <div className="ticker">
        <div className="ticker-track">
          {[0, 1].map((copy) => (
            <span key={copy} className="flex gap-12">
              <span>SEC EDGAR LINK · OK</span>
              <span>RESEARCH COMMITTEE · 4 AGENTS</span>
              <span>CLAIM LEDGER · APPEND-ONLY</span>
              <span>EVIDENCE AUDITOR · 6 VERDICTS</span>
              <span>JUDGE · WEIGHTED 100-POINT RUBRIC</span>
              <span>NOT INVESTMENT ADVICE</span>
            </span>
          ))}
        </div>
      </div>
    </>
  )
}
