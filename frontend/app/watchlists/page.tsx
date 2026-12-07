"use client"

import Link from "next/link"
import { FormEvent, useCallback, useEffect, useState } from "react"

import TopBar from "../../components/TopBar"
import { api, getAccessToken } from "../../lib/api"

type WatchlistItem = {
  company_id: string
  added_at: string | null
}

type Watchlist = {
  id: string
  name: string
  description: string | null
  company_count: number
  companies: WatchlistItem[]
  created_at: string | null
  updated_at: string | null
}

type Alert = {
  id: string
  type: string
  title: string
  message: string
  related_id: string | null
  related_type: string | null
  created_at: string | null
}

export default function WatchlistsPage() {
  const [signedIn, setSignedIn] = useState<boolean | null>(null)
  const [watchlists, setWatchlists] = useState<Watchlist[] | null>(null)
  const [alerts, setAlerts] = useState<Alert[] | null>(null)
  const [name, setName] = useState("")
  const [description, setDescription] = useState("")
  const [companyId, setCompanyId] = useState("")
  const [targetList, setTargetList] = useState<string | null>(null)
  const [checkResults, setCheckResults] = useState<Record<string, string>>({})
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  const load = useCallback(async () => {
    const [lists, alertData] = await Promise.all([
      api<{ watchlists: Watchlist[] }>("/api/v1/monitoring/watchlists"),
      api<{ alerts: Alert[] }>("/api/v1/monitoring/alerts"),
    ])
    setWatchlists(lists.watchlists)
    setAlerts(alertData.alerts)
  }, [])

  useEffect(() => {
    if (!getAccessToken()) {
      setSignedIn(false)
      return
    }
    setSignedIn(true)
    load().catch((err) => {
      setError(err instanceof Error ? err.message : "Failed to load monitoring data")
      setWatchlists([])
      setAlerts([])
    })
  }, [load])

  async function createWatchlist(event: FormEvent) {
    event.preventDefault()
    if (!name.trim()) return
    setBusy(true)
    setError(null)
    try {
      await api("/api/v1/monitoring/watchlists", {
        method: "POST",
        body: JSON.stringify({
          name: name.trim(),
          description: description.trim() || null,
        }),
      })
      setName("")
      setDescription("")
      await load()
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not create watchlist")
    } finally {
      setBusy(false)
    }
  }

  async function addCompany(watchlistId: string) {
    if (!companyId.trim()) return
    setBusy(true)
    setError(null)
    try {
      await api(`/api/v1/monitoring/watchlists/${watchlistId}/companies`, {
        method: "POST",
        body: JSON.stringify({ company_id: companyId.trim() }),
      })
      setCompanyId("")
      setTargetList(null)
      await load()
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not add company")
    } finally {
      setBusy(false)
    }
  }

  async function checkFilings(watchlistId: string) {
    setBusy(true)
    setError(null)
    try {
      const result = await api<{ checked: number }>(
        `/api/v1/monitoring/watchlists/${watchlistId}/check`,
        { method: "POST" },
      )
      setCheckResults((current) => ({
        ...current,
        [watchlistId]: `${result.checked} company(ies) checked · alerts refreshed`,
      }))
      await load()
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not check filings")
    } finally {
      setBusy(false)
    }
  }

  async function acknowledge(alertId: string) {
    setError(null)
    try {
      await api(`/api/v1/monitoring/alerts/${alertId}/acknowledge`, {
        method: "POST",
      })
      setAlerts((current) =>
        (current ?? []).filter((alert) => alert.id !== alertId),
      )
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not acknowledge alert")
    }
  }

  return (
    <>
      <TopBar />
      <main className="shell py-16">
        <p className="eyebrow mb-3">Entry 03</p>
        <h1 className="display text-4xl sm:text-6xl">Monitor</h1>
        <p className="mt-4 max-w-xl text-sm leading-relaxed text-white/45">
          Watchlists group the companies you follow; alerts surface new filings,
          restatements and thesis changes.
        </p>

        {error && (
          <p className="mt-8 rounded-lg border border-white/20 bg-white/[0.04] px-4 py-3 text-sm text-white/70">
            {error}
          </p>
        )}

        {signedIn === false && (
          <div className="card mt-10 max-w-lg p-8">
            <p className="eyebrow mb-3">Authentication required</p>
            <p className="text-sm text-white/55">
              Watchlists and alerts are private to your account.
            </p>
            <Link href="/auth/" className="btn btn-solid mt-6">
              Sign in
            </Link>
          </div>
        )}

        {signedIn && (
          <>
            <div className="mt-12 grid gap-10 lg:grid-cols-2">
              {/* Watchlists */}
              <section>
                <div className="mb-6 flex items-end justify-between">
                  <h2 className="display text-2xl">Watchlists</h2>
                  <span className="tag">{watchlists?.length ?? 0}</span>
                </div>

                <form onSubmit={createWatchlist} className="mb-6 space-y-3">
                  <input
                    className="field"
                    placeholder="New watchlist name"
                    value={name}
                    onChange={(event) => setName(event.target.value)}
                  />
                  <input
                    className="field"
                    placeholder="Description (optional)"
                    value={description}
                    onChange={(event) => setDescription(event.target.value)}
                  />
                  <button
                    className="btn btn-ghost"
                    type="submit"
                    disabled={busy || !name.trim()}
                  >
                    Create watchlist
                  </button>
                </form>

                {!watchlists && <div className="shimmer h-24 rounded-xl" />}
                {watchlists && watchlists.length === 0 && (
                  <p className="text-sm text-white/45">No watchlists yet.</p>
                )}

                <ul className="space-y-3">
                  {(watchlists ?? []).map((watchlist) => (
                    <li key={watchlist.id} className="card p-5">
                      <div className="flex items-center justify-between gap-3">
                        <div>
                          <p className="text-sm font-semibold">{watchlist.name}</p>
                          {watchlist.description && (
                            <p className="mt-1 text-xs text-white/40">
                              {watchlist.description}
                            </p>
                          )}
                        </div>
                        <span className="tag">{watchlist.company_count}</span>
                      </div>

                      {watchlist.companies.length > 0 && (
                        <ul className="mono mt-3 space-y-1 text-[10px] text-white/35">
                          {watchlist.companies.map((item) => (
                            <li key={item.company_id}>{item.company_id}</li>
                          ))}
                        </ul>
                      )}

                      {targetList === watchlist.id ? (
                        <div className="mt-4 flex gap-2">
                          <input
                            className="field !py-2 !text-xs"
                            placeholder="Company UUID"
                            value={companyId}
                            onChange={(event) => setCompanyId(event.target.value)}
                          />
                          <button
                            className="btn btn-solid !px-4 !py-2"
                            onClick={() => addCompany(watchlist.id)}
                            disabled={busy || !companyId.trim()}
                          >
                            Add
                          </button>
                        </div>
                      ) : (
                        <div className="mt-4 flex items-center justify-between">
                          <button
                            className="nav-link"
                            onClick={() => {
                              setTargetList(watchlist.id)
                              setCompanyId("")
                            }}
                          >
                            + Add company
                          </button>
                          <button
                            className="nav-link"
                            onClick={() => checkFilings(watchlist.id)}
                            disabled={busy}
                          >
                            Check filings
                          </button>
                        </div>
                      )}
                      {checkResults[watchlist.id] && (
                        <p className="mt-2 text-[11px] text-white/35">
                          {checkResults[watchlist.id]}
                        </p>
                      )}
                    </li>
                  ))}
                </ul>
              </section>

              {/* Alerts */}
              <section>
                <div className="mb-6 flex items-end justify-between">
                  <h2 className="display text-2xl">Alerts</h2>
                  <span className="tag">{alerts?.length ?? 0} unread</span>
                </div>

                {!alerts && <div className="shimmer h-24 rounded-xl" />}
                {alerts && alerts.length === 0 && (
                  <p className="text-sm text-white/45">No unread alerts.</p>
                )}

                <ul className="space-y-3">
                  {(alerts ?? []).map((alert) => (
                    <li key={alert.id} className="card p-5">
                      <div className="flex items-center justify-between gap-3">
                        <span className="tag">{alert.type}</span>
                        <span className="mono text-[10px] text-white/25">
                          {alert.created_at
                            ? new Date(alert.created_at).toLocaleString()
                            : ""}
                        </span>
                      </div>
                      <p className="mt-3 text-sm font-semibold">{alert.title}</p>
                      <p className="mt-1 text-xs leading-relaxed text-white/45">
                        {alert.message}
                      </p>
                      <button
                        className="nav-link mt-3"
                        onClick={() => acknowledge(alert.id)}
                      >
                        Acknowledge
                      </button>
                    </li>
                  ))}
                </ul>
              </section>
            </div>
          </>
        )}
      </main>
    </>
  )
}
