"use client"

import Link from "next/link"
import { useEffect, useState } from "react"

import TopBar from "../../components/TopBar"
import { ThesisSummary, api } from "../../lib/api"

export default function ThesesPage() {
  const [theses, setTheses] = useState<ThesisSummary[] | null>(null)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    api<{ theses: ThesisSummary[] }>("/api/v1/theses")
      .then((data) => setTheses(data.theses))
      .catch((err) =>
        setError(err instanceof Error ? err.message : "Failed to load theses"),
      )
  }, [])

  return (
    <>
      <TopBar />
      <main className="shell py-16">
        <div className="flex flex-wrap items-end justify-between gap-4">
          <div>
            <p className="eyebrow mb-3">Entry 02</p>
            <h1 className="display text-4xl sm:text-6xl">Theses</h1>
          </div>
          <span className="tag">{theses?.length ?? 0} total</span>
        </div>
        <p className="mt-4 max-w-xl text-sm leading-relaxed text-white/45">
          Append-only investment theses. Every edit records a new immutable
          version with a change reason, so the full reasoning trail survives.
        </p>

        {error && (
          <p className="mt-8 rounded-lg border border-white/20 bg-white/[0.04] px-4 py-3 text-sm text-white/70">
            {error}
          </p>
        )}

        <div className="mt-10">
          {!theses && !error && (
            <div className="space-y-3">
              {[0, 1, 2].map((index) => (
                <div key={index} className="shimmer h-16 rounded-xl" />
              ))}
            </div>
          )}

          {theses && theses.length === 0 && (
            <p className="text-sm text-white/45">
              No theses yet. Resolve a company first, then create a thesis from
              its page.
            </p>
          )}

          {theses && theses.length > 0 && (
            <div className="overflow-hidden rounded-xl border border-white/10">
              <table className="w-full text-left text-sm">
                <thead>
                  <tr className="border-b border-white/10 text-[10px] uppercase tracking-[0.2em] text-white/35">
                    <th className="px-5 py-4 font-medium">Title</th>
                    <th className="px-5 py-4 font-medium">Status</th>
                    <th className="px-5 py-4 font-medium">Versions</th>
                    <th className="px-5 py-4 font-medium">Created</th>
                    <th className="px-5 py-4" />
                  </tr>
                </thead>
                <tbody>
                  {theses.map((thesis) => (
                    <tr key={thesis.thesis_id} className="table-row">
                      <td className="px-5 py-4 font-medium">{thesis.title}</td>
                      <td className="px-5 py-4">
                        <span className="tag">{thesis.status}</span>
                      </td>
                      <td className="mono px-5 py-4 text-white/45">
                        {thesis.version_count}
                      </td>
                      <td className="mono px-5 py-4 text-[11px] text-white/35">
                        {thesis.created_at
                          ? new Date(thesis.created_at).toLocaleDateString()
                          : "—"}
                      </td>
                      <td className="px-5 py-4 text-right">
                        <Link
                          href={`/theses/detail/?id=${thesis.thesis_id}`}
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
        </div>

        <div className="mt-16">
          <Link href="/" className="nav-link">
            ← Back to overview
          </Link>
        </div>
      </main>
    </>
  )
}
