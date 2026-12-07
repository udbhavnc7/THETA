"use client"

import Link from "next/link"
import { FormEvent, useEffect, useState } from "react"

import TopBar from "../../components/TopBar"
import { api, clearTokens, getAccessToken, setTokens } from "../../lib/api"

type AuthUser = {
  user_id: string
  username: string
  email: string
  is_active: boolean
  roles: string[]
}

type TokenResponse = {
  access_token: string
  refresh_token: string
  token_type: string
  expires_in: number
  user: AuthUser
}

export default function AuthPage() {
  const [mode, setMode] = useState<"login" | "register">("login")
  const [identifier, setIdentifier] = useState("")
  const [email, setEmail] = useState("")
  const [password, setPassword] = useState("")
  const [user, setUser] = useState<AuthUser | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    if (!getAccessToken()) return
    api<AuthUser>("/api/v1/auth/me")
      .then(setUser)
      .catch(() => clearTokens())
  }, [])

  async function submit(event: FormEvent) {
    event.preventDefault()
    setBusy(true)
    setError(null)
    try {
      const body =
        mode === "login"
          ? { username: identifier.trim(), password }
          : { email: email.trim(), username: identifier.trim(), password }
      const tokens = await api<TokenResponse>(`/api/v1/auth/${mode}`, {
        method: "POST",
        body: JSON.stringify(body),
      })
      setTokens(tokens.access_token, tokens.refresh_token)
      setUser(tokens.user)
      setPassword("")
    } catch (err) {
      setError(err instanceof Error ? err.message : "Authentication failed")
    } finally {
      setBusy(false)
    }
  }

  function logout() {
    clearTokens()
    setUser(null)
  }

  return (
    <>
      <TopBar />
      <main className="shell py-16">
        <p className="eyebrow mb-3">Account</p>
        <h1 className="display text-4xl sm:text-6xl">
          {user ? "Signed in" : mode === "login" ? "Sign in" : "Create account"}
        </h1>

        {user ? (
          <div className="mt-10 max-w-md">
            <div className="card p-6">
              <p className="eyebrow mb-2">Identity</p>
              <p className="text-lg font-semibold">{user.username}</p>
              <p className="mono mt-1 text-[11px] text-white/35">{user.email}</p>
              <div className="mt-4 flex flex-wrap gap-2">
                {user.roles.map((role) => (
                  <span key={role} className="tag">
                    {role}
                  </span>
                ))}
              </div>
            </div>
            <div className="mt-6 flex gap-3">
              <Link href="/" className="btn btn-ghost">
                Home
              </Link>
              <button className="btn btn-solid" onClick={logout}>
                Sign out
              </button>
            </div>
          </div>
        ) : (
          <form onSubmit={submit} className="mt-10 max-w-md space-y-4">
            <div className="flex gap-2">
              {(["login", "register"] as const).map((option) => (
                <button
                  key={option}
                  type="button"
                  onClick={() => setMode(option)}
                  className={`btn !px-5 !py-2 ${
                    mode === option ? "btn-solid" : "btn-ghost"
                  }`}
                >
                  {option}
                </button>
              ))}
            </div>

            <input
              className="field"
              placeholder={mode === "login" ? "Username or email" : "Username"}
              value={identifier}
              onChange={(event) => setIdentifier(event.target.value)}
              autoComplete="username"
            />
            {mode === "register" && (
              <input
                className="field"
                type="email"
                placeholder="Email"
                value={email}
                onChange={(event) => setEmail(event.target.value)}
                autoComplete="email"
              />
            )}
            <input
              className="field"
              type="password"
              placeholder="Password"
              value={password}
              onChange={(event) => setPassword(event.target.value)}
              autoComplete={mode === "login" ? "current-password" : "new-password"}
            />

            {error && (
              <p className="rounded-lg border border-white/20 bg-white/[0.04] px-4 py-3 text-sm text-white/70">
                {error}
              </p>
            )}

            <button
              type="submit"
              className="btn btn-solid w-full"
              disabled={busy || !identifier.trim() || !password}
            >
              {busy ? "Please wait…" : mode === "login" ? "Sign in" : "Create account"}
            </button>
          </form>
        )}
      </main>
    </>
  )
}
