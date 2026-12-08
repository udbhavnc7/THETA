"use client"

import Link from "next/link"
import { useSearchParams } from "next/navigation"
import { Suspense, useEffect, useMemo, useState } from "react"

import TopBar from "../../components/TopBar"
import {
  API_BASE,
  AnalysisStatus,
  ClaimEntry,
  ClaimsResponse,
  DebateMessage,
  DebateMessagesResponse,
  JudgeReport,
  api,
} from "../../lib/api"

const ACTIVE_STATUSES = new Set(["queued", "running", "draft", "pending"])

const SCORE_MAXIMA: [string, number][] = [
  ["accuracy", 30],
  ["evidence", 25],
  ["reasoning", 20],
  ["counterargument", 15],
  ["uncertainty", 10],
]

const STATUS_STYLES: Record<string, string> = {
  verified: "bg-white text-black border-white",
  verified_refuted: "bg-white/15 text-white border-white/60",
  refuted: "bg-transparent text-white border-white line-through",
  contradicted: "bg-transparent text-white border-white line-through",
  unverified: "bg-transparent text-white/50 border-white/25",
  inconclusive: "bg-transparent text-white/50 border-white/25",
  pending: "bg-transparent text-white/35 border-white/15",
}

type StreamEvent = {
  type: "status" | "complete" | "error"
  analysis_id: string
  status: string
  claim_count: number
  verdict: string | null
  overall_score: number | null
  error_message: string | null
}

function StatusPill({ status }: { status: string }) {
  return (
    <span
      className={`inline-block rounded-full border px-2.5 py-0.5 text-[10px] uppercase tracking-[0.16em] ${
        STATUS_STYLES[status] ?? STATUS_STYLES.pending
      }`}
    >
      {status.replace(/_/g, " ")}
    </span>
  )
}

function friendlyAnalysisError(message: string): string | null {
  const lower = message.toLowerCase()
  if (lower.includes("tokens per day") || lower.includes("rate limit")) {
    return (
      "The AI provider's free-tier token quota is exhausted. A full debate " +
      "uses most of the daily allowance; it resets automatically. Try again " +
      "later or upgrade the Groq plan for more debates per day."
    )
  }
  return null
}

// ---------------------------------------------------------------------------
// Debate transcript
// ---------------------------------------------------------------------------

const STAGE_ORDER: [string, string][] = [
  ["opening", "Opening statements"],
  ["rebuttal", "Rebuttals"],
  ["closing", "Closing statements"],
]

const STAGE_HIDDEN_KEYS = new Set([
  "agent_type",
  "stage",
  "model_version",
  "prompt_version",
])

function humanise(key: string): string {
  return key.replace(/_/g, " ")
}

function ContentValue({ value }: { value: unknown }) {
  if (value === null || value === undefined) return null

  if (Array.isArray(value)) {
    if (value.length === 0) return null
    return (
      <ul className="space-y-1.5">
        {value.map((item, index) => (
          <li key={index} className="text-[13px] leading-relaxed text-white/60">
            {typeof item === "object" && item !== null ? (
              <ContentValue value={item} />
            ) : (
              <>
                <span className="mr-2 text-white/25">·</span>
                {String(item)}
              </>
            )}
          </li>
        ))}
      </ul>
    )
  }

  if (typeof value === "object") {
    const entries = Object.entries(value as Record<string, unknown>).filter(
      ([, item]) => item !== null && item !== undefined && item !== "",
    )
    if (entries.length === 0) return null
    const description = (value as Record<string, unknown>).description
    const rest = entries.filter(([key]) => key !== "description")
    return (
      <div className="space-y-1">
        {typeof description === "string" && description && (
          <p className="text-[13px] leading-relaxed text-white/60">{description}</p>
        )}
        {rest.length > 0 && (
          <div className="space-y-1">
            {rest.map(([key, item]) => (
              <div key={key} className="flex flex-wrap items-baseline gap-2">
                <span className="mono text-[9px] uppercase tracking-[0.14em] text-white/25">
                  {humanise(key)}
                </span>
                <span className="mono break-words text-[11px] text-white/45">
                  {typeof item === "object"
                    ? JSON.stringify(item)
                    : String(item)}
                </span>
              </div>
            ))}
          </div>
        )}
      </div>
    )
  }

  return (
    <p className="whitespace-pre-wrap text-[13px] leading-relaxed text-white/60">
      {String(value)}
    </p>
  )
}

function DebateMessageCard({
  message,
  side,
}: {
  message: DebateMessage
  side: "bull" | "bear"
}) {
  const content = message.content ?? {}
  const entries = Object.entries(content).filter(
    ([key, value]) =>
      !STAGE_HIDDEN_KEYS.has(key) &&
      value !== null &&
      value !== undefined &&
      value !== "" &&
      !(Array.isArray(value) && value.length === 0),
  )

  return (
    <article
      className={`card h-full p-6 ${
        side === "bull" ? "border-white/25" : "border-dashed border-white/20"
      }`}
    >
      <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2.5">
          <span
            className={`inline-block h-2 w-2 rounded-full ${
              side === "bull" ? "bg-white" : "border border-white/60"
            }`}
          />
          <p className="mono text-[10px] uppercase tracking-[0.2em] text-white/60">
            {side} · {message.stage}
          </p>
        </div>
        <span className="mono text-[9px] uppercase tracking-[0.12em] text-white/25">
          {message.agent_name ?? message.role}
        </span>
      </div>

      {entries.length === 0 ? (
        <p className="text-[13px] text-white/35">No content recorded.</p>
      ) : (
        <div className="space-y-4">
          {entries.map(([key, value]) => (
            <div key={key}>
              <p className="eyebrow mb-1.5">{humanise(key)}</p>
              <ContentValue value={value} />
            </div>
          ))}
        </div>
      )}
    </article>
  )
}

function DebateTranscript({
  messages,
  active,
}: {
  messages: DebateMessage[] | null
  active: boolean
}) {
  const grouped = useMemo(() => {
    const result: Record<string, DebateMessage[]> = {}
    for (const message of messages ?? []) {
      const stage = message.stage || "statement"
      result[stage] = result[stage] ?? []
      result[stage].push(message)
    }
    return result
  }, [messages])

  const orderedStages = useMemo(() => {
    const known = STAGE_ORDER.filter(([stage]) => grouped[stage]?.length)
    const extra = Object.keys(grouped).filter(
      (stage) => !STAGE_ORDER.some(([knownStage]) => knownStage === stage),
    )
    return [...known, ...extra.map((stage) => [stage, humanise(stage)] as [string, string])]
  }, [grouped])

  return (
    <section className="mt-12">
      <div className="mb-6 flex flex-wrap items-end justify-between gap-3">
        <div>
          <h2 className="display text-2xl">Debate transcript</h2>
          <p className="mt-2 text-sm text-white/40">
            Every opening, rebuttal and closing exactly as the agents argued it.
          </p>
        </div>
        <div className="flex items-center gap-3">
          {active && (
            <span className="mono animate-pulse text-[10px] uppercase tracking-[0.16em] text-white/35">
              live
            </span>
          )}
          <span className="tag">{messages?.length ?? 0} messages</span>
        </div>
      </div>

      {!messages && <div className="shimmer h-40 rounded-xl" />}
      {messages && messages.length === 0 && (
        <p className="text-sm text-white/45">
          The transcript is written as each stage completes.
        </p>
      )}

      <div className="space-y-10">
        {orderedStages.map(([stage, label]) => {
          const stageMessages = grouped[stage] ?? []
          const bulls = stageMessages.filter((message) => message.agent_type === "bull")
          const bears = stageMessages.filter((message) => message.agent_type !== "bull")
          return (
            <div key={stage}>
              <div className="mb-3 flex items-center gap-3">
                <p className="mono text-[10px] uppercase tracking-[0.22em] text-white/40">
                  {label}
                </p>
                <span className="hairline flex-1" />
              </div>
              <div className="grid gap-4 md:grid-cols-2">
                <div className="space-y-4">
                  {bulls.map((message) => (
                    <DebateMessageCard key={message.id} message={message} side="bull" />
                  ))}
                </div>
                <div className="space-y-4">
                  {bears.map((message) => (
                    <DebateMessageCard key={message.id} message={message} side="bear" />
                  ))}
                </div>
              </div>
            </div>
          )
        })}
      </div>
    </section>
  )
}

function DebateContent() {
  const searchParams = useSearchParams()
  const analysisId = searchParams.get("id")

  const [analysis, setAnalysis] = useState<AnalysisStatus | null>(null)
  const [judge, setJudge] = useState<JudgeReport | null>(null)
  const [claims, setClaims] = useState<ClaimEntry[] | null>(null)
  const [messages, setMessages] = useState<DebateMessage[] | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [transport, setTransport] = useState<"stream" | "poll" | null>(null)
  const [runPending, setRunPending] = useState(false)
  const [runNonce, setRunNonce] = useState(0)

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
        source = new EventSource(`${API_BASE}/api/v1/research/${analysisId}/stream`)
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
  }, [analysisId, runNonce])

  // Claims load as soon as the ledger exists; the judge report only exists
  // once the pipeline finishes.
  useEffect(() => {
    if (!analysisId) return
    let cancelled = false
    api<ClaimsResponse>(`/api/v1/research/${analysisId}/claims`)
      .then((data) => {
        if (!cancelled) setClaims(data.claims)
      })
      .catch(() => {
        if (!cancelled) setClaims([])
      })
    api<JudgeReport>(`/api/v1/research/${analysisId}/judge`)
      .then((data) => {
        if (!cancelled) setJudge(data)
      })
      .catch(() => {
        /* 404 until the judge has written the report */
      })
    return () => {
      cancelled = true
    }
  }, [analysisId, analysis?.status])

  useEffect(() => {
    if (!analysisId) return
    let cancelled = false
    const loadMessages = () => {
      api<DebateMessagesResponse>(`/api/v1/research/${analysisId}/messages`)
        .then((data) => {
          if (!cancelled) setMessages(data.messages)
        })
        .catch(() => {
          if (!cancelled) setMessages((current) => current ?? [])
        })
    }
    loadMessages()
    if (!analysis || !ACTIVE_STATUSES.has(analysis.status)) {
      return () => {
        cancelled = true
      }
    }
    const interval = setInterval(loadMessages, 4000)
    return () => {
      cancelled = true
      clearInterval(interval)
    }
  }, [analysisId, analysis?.status, analysis?.debate_message_count])

  const finished = useMemo(
    () => analysis?.status === "completed" || analysis?.status === "failed",
    [analysis?.status],
  )

  const verificationSummary = useMemo(() => {
    const counts: Record<string, number> = {}
    for (const claim of claims ?? []) {
      counts[claim.verification_status] =
        (counts[claim.verification_status] ?? 0) + 1
    }
    return counts
  }, [claims])

  const breakdownEntries = judge
    ? SCORE_MAXIMA.map(([key, maximum]) => ({
        key,
        maximum,
        value: Number(judge.score_breakdown?.[key] ?? 0),
      }))
    : []

  async function runInline(force = false) {
    if (!analysisId) return
    setRunPending(true)
    setError(null)
    try {
      await api(
        `/api/v1/research/${analysisId}/run${force ? "?force=true" : ""}`,
        { method: "POST" },
      )
      setAnalysis((previous) =>
        previous
          ? { ...previous, status: "queued", error_message: null }
          : previous,
      )
      setTransport(null)
      setJudge(null)
      setClaims(null)
      setMessages([])
      setRunNonce((value) => value + 1)
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Could not start the analysis",
      )
    } finally {
      setRunPending(false)
    }
  }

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
        {analysis?.as_of && <span className="tag">as of {analysis.as_of}</span>}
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
          {/* Summary strip */}
          <div className="mt-10 grid gap-5 sm:grid-cols-4">
            {([
              ["Claims", analysis.claim_count],
              ["Messages", analysis.debate_message_count],
              ["Verdict", analysis.verdict ?? "—"],
              ["Score", analysis.overall_score ?? "—"],
            ] as const).map(([label, value]) => (
              <div key={label} className="card p-5">
                <p className="eyebrow mb-2">{label}</p>
                <p className="display text-2xl">{value}</p>
              </div>
            ))}
          </div>

          {analysis.status === "failed" && analysis.error_message && (
            <div className="mt-8 rounded-lg border border-white/20 bg-white/[0.04] px-4 py-3">
              {friendlyAnalysisError(analysis.error_message) && (
                <p className="text-sm text-white/75">
                  {friendlyAnalysisError(analysis.error_message)}
                </p>
              )}
              <p className="mono mt-1 break-words text-[10px] leading-relaxed text-white/35">
                {analysis.error_message}
              </p>
            </div>
          )}

          {analysis.status !== "completed" && analysis.status !== "running" && (
            <div className="mt-4 flex flex-wrap items-center gap-3">
              <button
                className="btn btn-ghost"
                onClick={() => runInline()}
                disabled={runPending}
              >
                {runPending ? "Starting…" : "Run analysis now"}
              </button>
              <span className="text-[11px] text-white/35">
                Queues the committee on the worker, or runs it here when the
                queue is unavailable.
              </span>
            </div>
          )}

          {/* Judge report */}
          {judge ? (
            <section className="mt-12">
              <div className="mb-6 flex items-end justify-between">
                <h2 className="display text-2xl">Judge report</h2>
                <span className="tag">Independent</span>
              </div>

              <div className="card card-glow corners p-8">
                <div className="flex flex-wrap items-end justify-between gap-6">
                  <div>
                    <p className="eyebrow mb-2">Verdict</p>
                    <p className="display text-4xl capitalize">{judge.verdict}</p>
                  </div>
                  <div className="text-right">
                    <p className="eyebrow mb-2">Overall score</p>
                    <p className="display text-5xl">
                      {judge.overall_score}
                      <span className="text-xl text-white/30">/100</span>
                    </p>
                  </div>
                </div>

                <div className="mt-8 space-y-3">
                  {breakdownEntries.map(({ key, maximum, value }) => (
                    <div key={key}>
                      <div className="mb-1 flex items-center justify-between text-[10px] uppercase tracking-[0.2em]">
                        <span className="text-white/45">{key}</span>
                        <span className="mono text-white/45">
                          {value}/{maximum}
                        </span>
                      </div>
                      <div className="h-1 overflow-hidden rounded-full bg-white/10">
                        <div
                          className="h-full bg-white"
                          style={{
                            width: `${Math.min(100, (value / maximum) * 100)}%`,
                          }}
                        />
                      </div>
                    </div>
                  ))}
                </div>

                {judge.key_findings.length > 0 && (
                  <div className="mt-8">
                    <p className="eyebrow mb-3">Key findings</p>
                    <ul className="space-y-2 text-sm text-white/65">
                      {judge.key_findings.map((finding) => (
                        <li key={finding} className="flex gap-3">
                          <span className="text-white/25">·</span>
                          {finding}
                        </li>
                      ))}
                    </ul>
                  </div>
                )}

                <div className="mt-8 grid gap-5 md:grid-cols-2">
                  {judge.strongest_bull_argument && (
                    <div className="rounded-lg border border-white/10 p-5">
                      <p className="eyebrow mb-2">Strongest bull argument</p>
                      <p className="text-sm leading-relaxed text-white/60">
                        {judge.strongest_bull_argument}
                      </p>
                    </div>
                  )}
                  {judge.strongest_bear_argument && (
                    <div className="rounded-lg border border-white/10 p-5">
                      <p className="eyebrow mb-2">Strongest bear argument</p>
                      <p className="text-sm leading-relaxed text-white/60">
                        {judge.strongest_bear_argument}
                      </p>
                    </div>
                  )}
                </div>

                {([
                  ["Unsupported claims", judge.unsupported_claims],
                  ["Contradicted claims", judge.contradicted_claims],
                  ["Unresolved questions", judge.unresolved_questions],
                  ["Financial risks", judge.financial_risks],
                ] as const).map(([label, items]) =>
                  items && items.length > 0 ? (
                    <div key={label} className="mt-6">
                      <p className="eyebrow mb-2">{label}</p>
                      <ul className="space-y-1 text-sm text-white/55">
                        {items.map((item) => (
                          <li key={item}>· {item}</li>
                        ))}
                      </ul>
                    </div>
                  ) : null,
                )}

                {judge.limitations && (
                  <p className="mt-8 text-xs leading-relaxed text-white/30">
                    Limitations: {judge.limitations}
                  </p>
                )}
                <p className="mt-6 border-t border-white/10 pt-5 text-xs leading-relaxed text-white/30">
                  {judge.disclaimer_text}
                </p>
              </div>
            </section>
          ) : (
            finished &&
            analysis.status === "completed" && (
              <p className="mt-12 text-sm text-white/35">
                Judge report is being finalised…
              </p>
            )
          )}

          {/* Debate transcript */}
          <DebateTranscript
            messages={messages}
            active={Boolean(analysis && !finished)}
          />

          {/* Claim ledger */}
          <section className="mt-12">
            <div className="mb-6 flex flex-wrap items-end justify-between gap-3">
              <h2 className="display text-2xl">Claim ledger</h2>
              <div className="flex flex-wrap gap-2">
                {Object.entries(verificationSummary).map(([status, count]) => (
                  <span key={status} className="flex items-center gap-2">
                    <StatusPill status={status} />
                    <span className="mono text-[10px] text-white/30">{count}</span>
                  </span>
                ))}
              </div>
            </div>

            {!claims && <div className="shimmer h-24 rounded-xl" />}
            {claims && claims.length === 0 && (
              <p className="text-sm text-white/45">
                No claims extracted yet. The ledger is written after the debate.
              </p>
            )}

            <ul className="space-y-3">
              {(claims ?? []).map((claim) => (
                <li key={claim.id} className="card p-5">
                  <div className="flex flex-wrap items-center justify-between gap-3">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="mono text-[10px] text-white/30">
                        {claim.claim_id}
                      </span>
                      <span className="tag">{claim.category}</span>
                      {claim.position && (
                        <span className="tag">{claim.position}</span>
                      )}
                    </div>
                    <StatusPill status={claim.verification_status} />
                  </div>
                  <p className="mt-3 text-sm leading-relaxed text-white/75">
                    {claim.statement}
                  </p>
                  {claim.verification?.justification && (
                    <p className="mt-2 text-xs leading-relaxed text-white/40">
                      Auditor: {claim.verification.justification}
                    </p>
                  )}
                  {claim.evidence.length > 0 && (
                    <ul className="mt-3 space-y-1 border-l border-white/10 pl-4">
                      {claim.evidence.map((evidence, index) => (
                        <li
                          key={`${claim.id}-${index}`}
                          className="text-[11px] leading-relaxed text-white/35"
                        >
                          {evidence.section_name ?? "Filing"}
                          {evidence.accession_number
                            ? ` · ${evidence.accession_number}`
                            : ""}
                          {evidence.excerpt ? ` — ${evidence.excerpt}` : ""}
                        </li>
                      ))}
                    </ul>
                  )}
                </li>
              ))}
            </ul>
          </section>

          {/* Agent runs */}
          <section className="mt-12">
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
          </section>

          {analysis.disclaimer_text && !judge && (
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
