"use client"

import Link from "next/link"
import { useEffect, useState } from "react"

import TopBar from "../../components/TopBar"
import { API_BASE, api, clearTokens, getAccessToken } from "../../lib/api"

type AuthUser = {
  user_id: string
  username: string
  email: string
  is_active: boolean
  roles: string[]
}

type Health = {
  status: string
  version: string
  environment: string
  dependencies: Record<string, string>
  llm_provider: string
}

export default function SettingsPage() {
  const [user, setUser] = useState<AuthUser | null>(null)
  const [health, setHealth] = useState<Health | null>(null)
  const [signedIn, setSignedIn] = useState(false)

  useEffect(() => {
    if (getAccessToken()) {
      api<AuthUser>("/api/v1/auth/me")
        .then((data) => {
          setUser(data)
          setSignedIn(true)
        })
        .catch(() => clearTokens())
    }
    api<Health>("/api/v1/system/health")
      .then(setHealth)
      .catch(() => setHealth(null))
  }, [])

  function signOut() {
    clearTokens()
    setUser(null)
    setSignedIn(false)
  }

  return (
    <>
      <TopBar />
      <main className="shell py-16">
        <p className="eyebrow mb-3">Configuration</p>
        <h1 className="display text-4xl sm:text-6xl">Settings</h1>

        <div className="mt-12 grid gap-5 lg:grid-cols-2">
          {/* Account */}
          <section className="card card-glow corners p-8">
            <h2 className="eyebrow mb-6">Account</h2>
            {signedIn && user ? (
              <>
                <p className="text-xl font-semibold">{user.username}</p>
                <p className="mono mt-1 text-[11px] text-white/35">{user.email}</p>
                <div className="mt-4 flex flex-wrap gap-2">
                  {user.roles.map((role) => (
                    <span key={role} className="tag">
                      {role}
                    </span>
                  ))}
                </div>
                <div className="mt-8 flex gap-3">
                  <Link href="/auth/" className="btn btn-ghost">
                    Manage
                  </Link>
                  <button className="btn btn-solid" onClick={signOut}>
                    Sign out
                  </button>
                </div>
              </>
            ) : (
              <>
                <p className="text-sm text-white/50">
                  You are browsing as a guest. Sign in to keep watchlists and
                  alerts private to your account.
                </p>
                <Link href="/auth/" className="btn btn-solid mt-8">
                  Sign in
                </Link>
              </>
            )}
          </section>

          {/* System */}
          <section className="card p-8">
            <h2 className="eyebrow mb-6">System status</h2>
            {!health && <div className="shimmer h-20 rounded-lg" />}
            {health && (
              <>
                <div className="flex items-center gap-3">
                  <span className="status-dot" />
                  <span className="text-sm">
                    API {health.status} · v{health.version} · {health.environment}
                  </span>
                </div>
                <dl className="mt-6 space-y-3 text-sm">
                  {Object.entries(health.dependencies).map(([name, value]) => (
                    <div key={name} className="flex items-center justify-between">
                      <dt className="text-white/40">{name}</dt>
                      <dd className={value === "ok" ? "text-white" : "text-white/40"}>
                        {value}
                      </dd>
                    </div>
                  ))}
                  <div className="flex items-center justify-between">
                    <dt className="text-white/40">LLM provider</dt>
                    <dd>{health.llm_provider}</dd>
                  </div>
                </dl>
              </>
            )}
          </section>

          {/* Appearance */}
          <section className="card p-8">
            <h2 className="eyebrow mb-6">Appearance</h2>
            <div className="flex items-center justify-between rounded-lg border border-white/10 p-4">
              <div>
                <p className="text-sm font-medium">Monochrome</p>
                <p className="mt-1 text-xs text-white/40">
                  Black mirror, white light. The only theme.
                </p>
              </div>
              <div className="flex overflow-hidden rounded-full border border-white/20">
                <span className="h-6 w-6 bg-[#050506]" />
                <span className="h-6 w-6 bg-[#f4f4f2]" />
              </div>
            </div>
          </section>

          {/* Links */}
          <section className="card p-8">
            <h2 className="eyebrow mb-6">Resources</h2>
            <ul className="space-y-3 text-sm">
              {[
                ["API documentation", `${API_BASE}/docs`],
                ["System health", `${API_BASE}/health`],
                ["Repository", "https://github.com/udbhavnc7/THETA"],
              ].map(([label, href]) => (
                <li key={label} className="flex items-center justify-between">
                  <span className="text-white/45">{label}</span>
                  <a
                    href={href}
                    target="_blank"
                    rel="noreferrer"
                    className="nav-link"
                  >
                    Open ↗
                  </a>
                </li>
              ))}
            </ul>
          </section>
        </div>

        <p className="mt-14 max-w-2xl text-xs leading-relaxed text-white/30">
          THETA generates AI research for informational purposes only. It is not
          investment advice. Verify all facts against primary SEC filings before
          making any investment decision.
        </p>
      </main>
    </>
  )
}
