"use client"

import Link from "next/link"
import { useRouter, useSearchParams } from "next/navigation"
import { FormEvent, Suspense, useCallback, useEffect, useState } from "react"

import TopBar from "../../../components/TopBar"
import { ThesisAnalysis, ThesisDetail, api } from "../../../lib/api"

function ThesisDetailContent() {
  const searchParams = useSearchParams()
  const thesisId = searchParams.get("id")
  const router = useRouter()
  const [thesis, setThesis] = useState<ThesisDetail | null>(null)
  const [analyses, setAnalyses] = useState<ThesisAnalysis[] | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [content, setContent] = useState("")
  const [reason, setReason] = useState("")
  const [saving, setSaving] = useState(false)
  const [starting, setStarting] = useState(false)

  const load = useCallback(() => {
    if (!thesisId) return
    api<ThesisDetail>(`/api/v1/theses/${thesisId}`)
      .then(setThesis)
      .catch((err) =>
        setError(err instanceof Error ? err.message : "Failed to load thesis"),
      )
    api<{ analyses: ThesisAnalysis[] }>(`/api/v1/theses/${thesisId}/analyses`)
      .then((data) => setAnalyses(data.analyses))
      .catch(() => setAnalyses([]))
  }, [thesisId])

  useEffect(load, [load])

  async function runDebate() {
    if (!thesis) return
    const version =
      thesis.current_version ?? thesis.versions[thesis.versions.length - 1]
    if (!version) return
    setStarting(true)
    setError(null)
    try {
      const analysis = await api<{ analysis_id: string }>("/api/v1/research", {
        method: "POST",
        body: JSON.stringify({
          company_id: thesis.company_id,
          thesis_version_id: version.id,
        }),
      })
      router.push(`/debate/?id=${analysis.analysis_id}`)
    } catch (err) {
      setError(
        err instanceof Error
          ? `Could not start debate: ${err.message}`
          : "Could not start debate",
      )
      setStarting(false)
    }
  }

  async function addVersion(event: FormEvent) {
    event.preventDefault()
    if (!thesisId || !content.trim()) return
    setSaving(true)
    setError(null)
    try {
      await api(`/api/v1/theses/${thesisId}`, {
        method: "PATCH",
        body: JSON.stringify({
          content: content.trim(),
          change_reason: reason.trim() || undefined,
        }),
      })
      setContent("")
      setReason("")
      load()
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not add version")
    } finally {
      setSaving(false)
    }
  }

  return (
    <>
      <Link href="/theses/" className="nav-link">
        ← All theses
      </Link>

      {error && (
        <p className="mt-6 rounded-lg border border-white/20 bg-white/[0.04] px-4 py-3 text-sm text-white/70">
          {error}
        </p>
      )}

      {!thesis && !error && <div className="shimmer mt-8 h-48 rounded-xl" />}

      {thesis && (
        <>
          <div className="mt-8 flex flex-wrap items-center gap-3">
            <span className="tag">{thesis.status}</span>
            <span className="mono text-[11px] text-white/35">
              {thesis.version_count} version{thesis.version_count === 1 ? "" : "s"}
            </span>
          </div>
          <h1 className="display mt-4 text-4xl sm:text-6xl">{thesis.title}</h1>
          <p className="mt-3 max-w-xl text-sm leading-relaxed text-white/45">
            Horizon: {thesis.investment_horizon || "not specified"} · Company{" "}
            <Link
              href={`/companies/?id=${thesis.company_id}`}
              className="mono text-white/60 underline decoration-white/25 underline-offset-4 hover:text-white"
            >
              {thesis.company_id}
            </Link>
          </p>
          <div className="mt-6 flex flex-wrap gap-3">
            <button
              className="btn btn-solid"
              onClick={runDebate}
              disabled={starting || thesis.versions.length === 0}
            >
              {starting ? "Starting…" : "Debate this thesis"}
            </button>
            <Link
              href={`/companies/?id=${thesis.company_id}`}
              className="btn btn-ghost"
            >
              Company workspace
            </Link>
          </div>

          {(thesis.catalysts.length > 0 || thesis.assumptions_json.length > 0) && (
            <div className="mt-8 grid gap-5 md:grid-cols-2">
              <div className="card p-6">
                <p className="eyebrow mb-4">Catalysts</p>
                {thesis.catalysts.length === 0 && (
                  <p className="text-sm text-white/35">None recorded.</p>
                )}
                <ul className="space-y-2 text-sm text-white/60">
                  {thesis.catalysts.map((item) => (
                    <li key={item}>· {item}</li>
                  ))}
                </ul>
              </div>
              <div className="card p-6">
                <p className="eyebrow mb-4">Assumptions</p>
                {thesis.assumptions_json.length === 0 && (
                  <p className="text-sm text-white/35">None recorded.</p>
                )}
                <ul className="space-y-2 text-sm text-white/60">
                  {thesis.assumptions_json.map((item) => (
                    <li key={item}>· {item}</li>
                  ))}
                </ul>
              </div>
            </div>
          )}

          <section className="mt-12">
            <div className="mb-6 flex flex-wrap items-end justify-between gap-3">
              <div>
                <h2 className="display text-2xl">Linked debates</h2>
                <p className="mt-2 text-sm text-white/40">
                  Every analysis runs against an immutable version of this thesis.
                </p>
              </div>
              <span className="tag">{analyses?.length ?? 0}</span>
            </div>

            {!analyses && <div className="shimmer h-24 rounded-xl" />}
            {analyses && analyses.length === 0 && (
              <p className="text-sm text-white/45">
                No debate has been linked to this thesis yet. Use “Debate this
                thesis” to test the current version against the evidence.
              </p>
            )}

            <ul className="space-y-2">
              {(analyses ?? []).map((analysis) => (
                <li key={analysis.analysis_id}>
                  <Link
                    href={`/debate/?id=${analysis.analysis_id}`}
                    className="table-row flex flex-wrap items-center justify-between gap-4 rounded-lg border border-white/10 px-4 py-3"
                  >
                    <div className="min-w-0">
                      <p className="text-sm text-white/70">
                        {analysis.verdict
                          ? `Verdict: ${analysis.verdict}`
                          : "In progress"}
                        {analysis.thesis_version_number && (
                          <span className="mono ml-3 text-[10px] text-white/30">
                            v{analysis.thesis_version_number}
                          </span>
                        )}
                      </p>
                      <p className="mono mt-1 text-[10px] text-white/30">
                        {analysis.created_at
                          ? new Date(analysis.created_at).toLocaleString()
                          : ""}
                        {analysis.as_of
                          ? ` · as of ${analysis.as_of.slice(0, 10)}`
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

          <div className="mt-12">
            <div className="mb-6 flex items-end justify-between">
              <h2 className="display text-2xl">Version history</h2>
              <span className="tag">Append-only</span>
            </div>
            <ol className="relative space-y-4 border-l border-white/10 pl-6">
              {thesis.versions
                .slice()
                .sort((a, b) => b.version_number - a.version_number)
                .map((version) => (
                  <li key={version.id} className="card p-5">
                    <div className="flex items-center justify-between">
                      <span className="mono text-[11px] text-white/35">
                        v{version.version_number}
                      </span>
                      <span className="mono text-[10px] text-white/25">
                        {version.created_at
                          ? new Date(version.created_at).toLocaleString()
                          : ""}
                      </span>
                    </div>
                    <p className="mt-3 text-sm leading-relaxed text-white/70">
                      {version.content}
                    </p>
                    {version.invalidation_reason && (
                      <p className="mt-2 text-xs text-white/35">
                        Invalidated: {version.invalidation_reason}
                      </p>
                    )}
                  </li>
                ))}
            </ol>
          </div>

          <form onSubmit={addVersion} className="mt-12 max-w-2xl space-y-3">
            <h2 className="display text-2xl">New version</h2>
            <textarea
              className="field !rounded-xl"
              rows={4}
              placeholder="Updated thesis content…"
              value={content}
              onChange={(event) => setContent(event.target.value)}
            />
            <input
              className="field"
              placeholder="Change reason (optional)"
              value={reason}
              onChange={(event) => setReason(event.target.value)}
            />
            <button
              className="btn btn-solid"
              type="submit"
              disabled={saving || !content.trim()}
            >
              {saving ? "Saving…" : "Append version"}
            </button>
          </form>
        </>
      )}
    </>
  )
}

export default function ThesisDetailPage() {
  return (
    <>
      <TopBar />
      <main className="shell py-16">
        <Suspense fallback={<div className="shimmer mt-8 h-48 rounded-xl" />}>
          <ThesisDetailContent />
        </Suspense>
      </main>
    </>
  )
}
