"use client"

import Link from "next/link"
import { useRouter } from "next/navigation"
import { FormEvent, useState } from "react"

import TopBar from "../../components/TopBar"
import {
  CompanyProfile,
  SearchHit,
  SearchResponse,
  api,
} from "../../lib/api"

export default function DiscoverPage() {
  const router = useRouter()
  const [query, setQuery] = useState("")
  const [hits, setHits] = useState<SearchHit[] | null>(null)
  const [message, setMessage] = useState<string | null>(null)
  const [loading, setLoading] = useState(false)
  const [resolving, setResolving] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)

  async function search(event?: FormEvent) {
    event?.preventDefault()
    const q = query.trim()
    if (!q) return
    setLoading(true)
    setError(null)
    setMessage(null)
    try {
      const data = await api<SearchResponse>(
        `/api/v1/companies/search?q=${encodeURIComponent(q)}`,
      )
      setHits(data.results)
      setMessage(data.message)
    } catch (err) {
      setError(err instanceof Error ? err.message : "Search failed")
      setHits(null)
    } finally {
      setLoading(false)
    }
  }

  async function resolve(hit: SearchHit) {
    setResolving(hit.cik)
    setError(null)
    try {
      const company = await api<CompanyProfile>("/api/v1/companies/resolve", {
        method: "POST",
        body: JSON.stringify({
          cik: hit.cik,
          name: hit.name,
          ticker: hit.ticker,
          exchange: hit.exchange,
        }),
      })
      router.push(`/companies/?id=${company.id}`)
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not resolve company")
      setResolving(null)
    }
  }

  return (
    <>
      <TopBar />
      <main className="shell py-16">
        <p className="eyebrow mb-3">Entry 01</p>
        <h1 className="display text-4xl sm:text-6xl">Discover a company</h1>
        <p className="mt-4 max-w-xl text-sm leading-relaxed text-white/45">
          Search SEC EDGAR by company name or ticker. Selecting a result
          persists its CIK, name and listing, then ingests filings and
          financials in the background.
        </p>

        <form onSubmit={search} className="mt-10 flex max-w-2xl gap-3">
          <input
            className="field"
            placeholder="Apple, AAPL, Microsoft…"
            value={query}
            onChange={(event) => setQuery(event.target.value)}
            aria-label="Company name or ticker"
          />
          <button className="btn btn-solid shrink-0" type="submit" disabled={loading}>
            {loading ? "Searching…" : "Search"}
          </button>
        </form>

        {error && (
          <p className="mt-6 max-w-2xl rounded-lg border border-white/20 bg-white/[0.04] px-4 py-3 text-sm text-white/70">
            {error}
          </p>
        )}

        <div className="mt-10 max-w-2xl">
          {loading && (
            <div className="space-y-3">
              {[0, 1, 2].map((index) => (
                <div key={index} className="shimmer h-20 rounded-xl" />
              ))}
            </div>
          )}

          {!loading && hits !== null && hits.length === 0 && (
            <p className="text-sm text-white/45">{message ?? "No matches found."}</p>
          )}

          {!loading && hits !== null && hits.length > 0 && (
            <ul className="space-y-3">
              {hits.map((hit) => (
                <li
                  key={`${hit.cik}-${hit.ticker ?? ""}`}
                  className="card flex items-center justify-between gap-6 p-5"
                >
                  <div className="min-w-0">
                    <p className="truncate text-sm font-semibold">{hit.name}</p>
                    <p className="mono mt-1 text-[11px] text-white/35">
                      CIK {hit.cik}
                      {hit.ticker ? ` · ${hit.ticker}` : ""}
                      {hit.exchange ? ` · ${hit.exchange}` : ""}
                    </p>
                  </div>
                  <button
                    className="btn btn-ghost shrink-0 !px-4 !py-2"
                    onClick={() => resolve(hit)}
                    disabled={resolving === hit.cik}
                  >
                    {resolving === hit.cik ? "Resolving…" : "Open"}
                  </button>
                </li>
              ))}
            </ul>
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
