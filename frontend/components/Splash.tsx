"use client"

import { useCallback, useEffect, useState } from "react"

const SPLASH_KEY = "theta-splash-seen"
const HOLD_MS = 3200
const FADE_MS = 900

/**
 * Full-screen monochrome splash. Shows once per browser session, is
 * skippable, and respects prefers-reduced-motion (shortened hold).
 */
export default function Splash() {
  const [visible, setVisible] = useState(false)
  const [leaving, setLeaving] = useState(false)

  useEffect(() => {
    if (sessionStorage.getItem(SPLASH_KEY)) return
    setVisible(true)
    const reduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches
    const timer = window.setTimeout(
      () => setLeaving(true),
      reduced ? 600 : HOLD_MS,
    )
    return () => window.clearTimeout(timer)
  }, [])

  const finish = useCallback(() => {
    setLeaving(true)
  }, [])

  useEffect(() => {
    if (!leaving) return
    sessionStorage.setItem(SPLASH_KEY, "1")
    const timer = window.setTimeout(() => setVisible(false), FADE_MS)
    return () => window.clearTimeout(timer)
  }, [leaving])

  if (!visible) return null

  return (
    <div
      className={`splash ${leaving ? "is-leaving" : ""}`}
      role="presentation"
      aria-hidden={leaving}
    >
      <div className="beam" style={{ left: "6%" }} />
      <div className="beam" style={{ left: "38%" }} />
      <div className="beam" style={{ left: "70%" }} />

      <div className="splash-stage">
        <div className="wordmark wordmark-glass splash-word">THETA</div>
        <p className="splash-tagline">Evidence-first research intelligence</p>
        <div className="splash-progress">
          <span />
        </div>
      </div>

      <button className="splash-skip" onClick={finish} type="button">
        Skip intro
      </button>
    </div>
  )
}
