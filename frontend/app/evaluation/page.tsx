"use client"

import Link from "next/link"
import { FormEvent, useCallback, useEffect, useState } from "react"

import TopBar from "../../components/TopBar"
import { api } from "../../lib/api"

type ScenarioConfig = {
  analysis_ids?: string[]
  expected_verdicts?: Record<string, string>
}

type Scenario = {
  id: string
  name: string
  description: string | null
  config: ScenarioConfig
  is_active: boolean
  created_at: string | null
}

type Metrics = {
  total_runs: number
  average_metrics: {
    avg_verdict_accuracy: number | null
    avg_precision: number | null
    avg_recall: number | null
  }
}

type RunResult = {
  scenario_id: string
  run_id: string
  status: string
  analyses_replayed: number
  analyses_scored: number
  message: string
  metrics: {
    verdict_accuracy: number | null
    precision: number | null
    recall: number | null
  }
}

const VERDICTS = ["supports", "contradicts", "draw", "inconclusive"]

function splitIds(value: string): string[] {
  return value
    .split(/[\s,]+/)
    .map((item) => item.trim())
    .filter(Boolean)
}

export default function EvaluationPage() {
  const [metrics, setMetrics] = useState<Metrics | null>(null)
  const [scenarios, setScenarios] = useState<Scenario[] | null>(null)
  const [error, setError] = useState<string | null>(null)

  const [startDate, setStartDate] = useState("")
  const [endDate, setEndDate] = useState("")

  const [name, setName] = useState("")
  const [description, setDescription] = useState("")
  const [analysisIds, setAnalysisIds] = useState("")
  const [expectations, setExpectations] = useState("")

  const [runResults, setRunResults] = useState<Record<string, RunResult>>({})
  const [busy, setBusy] = useState(false)

  const loadMetrics = useCallback(async () => {
    const params = new URLSearchParams()
    if (startDate) params.set("start_date", startDate)
    if (endDate) params.set("end_date", endDate)
    const suffix = params.toString() ? `?${params.toString()}` : ""
    setMetrics(await api<Metrics>(`/api/v1/evaluation/metrics${suffix}`))
  }, [startDate, endDate])

  const loadScenarios = useCallback(async () => {
    const data = await api<{ scenarios: Scenario[] }>(
      "/api/v1/evaluation/scenarios",
    )
    setScenarios(data.scenarios)
  }, [])

  useEffect(() => {
    Promise.all([loadMetrics(), loadScenarios()]).catch((err) =>
      setError(err instanceof Error ? err.message : "Failed to load evaluation data"),
    )
  }, [loadMetrics, loadScenarios])

  async function createScenario(event: FormEvent) {
    event.preventDefault()
    const ids = splitIds(analysisIds)
    if (!name.trim() || ids.length === 0) return
    setBusy(true)
    setError(null)
    try {
      const expected: Record<string, string> = {}
      for (const line of expectations.split("\n")) {
        const [key, verdict] = line.split("=")
        const id = key?.trim()
        const value = verdict?.trim().toLowerCase()
        if (id && value && VERDICTS.includes(value)) expected[id] = value
      }
      const config: ScenarioConfig = { analysis_ids: ids }
      if (Object.keys(expected).length > 0) config.expected_verdicts = expected

      await api("/api/v1/evaluation/scenarios", {
        method: "POST",
        body: JSON.stringify({
          name: name.trim(),
          description: description.trim() || null,
          config,
        }),
      })
      setName("")
      setDescription("")
      setAnalysisIds("")
      setExpectations("")
      await loadScenarios()
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not create scenario")
    } finally {
      setBusy(false)
    }
  }

  async function runScenario(scenarioId: string) {
    setBusy(true)
    setError(null)
    try {
      const result = await api<RunResult>(
        `/api/v1/evaluation/scenarios/${scenarioId}/run`,
        { method: "POST" },
      )
      setRunResults((current) => ({ ...current, [scenarioId]: result }))
      await Promise.all([loadMetrics(), loadScenarios()])
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not run scenario")
    } finally {
      setBusy(false)
    }
  }

  const cards: [string, number | null | undefined][] = [
    ["Total runs", metrics?.total_runs],
    ["Avg verdict accuracy", metrics?.average_metrics.avg_verdict_accuracy],
    ["Avg precision", metrics?.average_metrics.avg_precision],
    ["Avg recall", metrics?.average_metrics.avg_recall],
  ]

  return (
    <>
      <TopBar />
      <main className="shell py-16">
        <p className="eyebrow mb-3">Entry 04</p>
        <h1 className="display text-4xl sm:text-6xl">Evaluate</h1>
        <p className="mt-4 max-w-xl text-sm leading-relaxed text-white/45">
          Replay recorded analyses against expected verdicts and track the
          committee&apos;s accuracy over time.
        </p>

        {error && (
          <p className="mt-8 rounded-lg border border-white/20 bg-white/[0.04] px-4 py-3 text-sm text-white/70">
            {error}
          </p>
        )}

        {/* Metrics */}
        <section className="mt-12">
          <div className="mb-6 flex flex-wrap items-end justify-between gap-4">
            <h2 className="display text-2xl">Metrics</h2>
            <div className="flex flex-wrap items-center gap-2">
              <input
                type="date"
                className="field !w-auto !py-2 !text-xs"
                value={startDate}
                onChange={(event) => setStartDate(event.target.value)}
                aria-label="Start date"
              />
              <input
                type="date"
                className="field !w-auto !py-2 !text-xs"
                value={endDate}
                onChange={(event) => setEndDate(event.target.value)}
                aria-label="End date"
              />
              <button className="btn btn-ghost !px-4 !py-2" onClick={() => loadMetrics()}>
                Refresh
              </button>
            </div>
          </div>
          <div className="grid gap-5 sm:grid-cols-4">
            {cards.map(([label, value]) => (
              <div key={label} className="card p-5">
                <p className="eyebrow mb-2">{label}</p>
                <p className="display text-2xl">
                  {value === null || value === undefined ? "—" : value}
                </p>
              </div>
            ))}
          </div>
        </section>

        {/* Create scenario */}
        <section className="mt-14 max-w-2xl">
          <div className="hairline mb-8" />
          <h2 className="display text-2xl">New scenario</h2>
          <p className="mt-2 text-sm text-white/45">
            A scenario replays one or more recorded analyses. Add expected
            verdicts to score them.
          </p>
          <form onSubmit={createScenario} className="mt-5 space-y-3">
            <input
              className="field"
              placeholder="Scenario name"
              value={name}
              onChange={(event) => setName(event.target.value)}
            />
            <input
              className="field"
              placeholder="Description (optional)"
              value={description}
              onChange={(event) => setDescription(event.target.value)}
            />
            <textarea
              className="field !rounded-xl"
              rows={2}
              placeholder="Analysis IDs, comma or space separated"
              value={analysisIds}
              onChange={(event) => setAnalysisIds(event.target.value)}
            />
            <textarea
              className="field !rounded-xl"
              rows={2}
              placeholder={"Expected verdicts, one per line:\n<analysis-id>=supports"}
              value={expectations}
              onChange={(event) => setExpectations(event.target.value)}
            />
            <button
              className="btn btn-ghost"
              type="submit"
              disabled={busy || !name.trim() || splitIds(analysisIds).length === 0}
            >
              Create scenario
            </button>
          </form>
        </section>

        {/* Scenarios */}
        <section className="mt-14">
          <div className="mb-6 flex items-end justify-between">
            <h2 className="display text-2xl">Scenarios</h2>
            <span className="tag">{scenarios?.length ?? 0}</span>
          </div>

          {!scenarios && <div className="shimmer h-24 rounded-xl" />}
          {scenarios && scenarios.length === 0 && (
            <p className="text-sm text-white/45">
              No scenarios yet. Create one above.
            </p>
          )}

          <ul className="space-y-3">
            {(scenarios ?? []).map((scenario) => {
              const result = runResults[scenario.id]
              return (
                <li key={scenario.id} className="card p-5">
                  <div className="flex flex-wrap items-center justify-between gap-3">
                    <div>
                      <p className="text-sm font-semibold">{scenario.name}</p>
                      {scenario.description && (
                        <p className="mt-1 text-xs text-white/40">
                          {scenario.description}
                        </p>
                      )}
                    </div>
                    <div className="flex items-center gap-3">
                      <span className="tag">
                        {scenario.is_active ? "active" : "run"}
                      </span>
                      <button
                        className="btn btn-ghost !px-4 !py-2"
                        onClick={() => runScenario(scenario.id)}
                        disabled={busy}
                      >
                        Run
                      </button>
                    </div>
                  </div>
                  <p className="mono mt-3 text-[10px] text-white/30">
                    {(scenario.config.analysis_ids ?? []).length} analyses
                    {scenario.config.expected_verdicts
                      ? ` · ${Object.keys(scenario.config.expected_verdicts).length} expectations`
                      : ""}
                  </p>
                  {result && (
                    <div className="mt-4 rounded-lg border border-white/10 bg-white/[0.03] p-4">
                      <p className="text-xs text-white/55">{result.message}</p>
                      <p className="mono mt-2 text-[11px] text-white/35">
                        accuracy {result.metrics.verdict_accuracy ?? "—"} · precision{" "}
                        {result.metrics.precision ?? "—"} · recall{" "}
                        {result.metrics.recall ?? "—"}
                      </p>
                    </div>
                  )}
                </li>
              )
            })}
          </ul>
        </section>

        <div className="mt-16">
          <Link href="/" className="nav-link">
            ← Back to overview
          </Link>
        </div>
      </main>
    </>
  )
}
