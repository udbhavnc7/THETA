import Link from "next/link"

import Splash from "../components/Splash"
import Stage from "../components/Stage"
import TopBar from "../components/TopBar"

const COMMITTEE = [
  {
    id: "01",
    title: "Bull Analyst",
    body: "Builds the strongest evidence-backed case for the company from filings and financial facts.",
  },
  {
    id: "02",
    title: "Bear Analyst",
    body: "Attacks the thesis: deteriorating trends, competitive threats, governance risk, red flags.",
  },
  {
    id: "03",
    title: "Evidence Auditor",
    body: "Checks every material claim against the cited SEC filing. Six verdicts, no hand-waving.",
  },
  {
    id: "04",
    title: "Independent Judge",
    body: "Scores accuracy, evidence, reasoning, counterargument and uncertainty. Issues the final verdict.",
  },
]

const ENTRIES = [
  {
    href: "/discover",
    kicker: "Entry 01",
    title: "Discover",
    body: "Search SEC EDGAR by name or ticker, resolve a company, and pull its filings and financials.",
  },
  {
    href: "/theses",
    kicker: "Entry 02",
    title: "Theses",
    body: "Versioned, append-only investment theses with assumptions, catalysts and invalidation history.",
  },
  {
    href: "/dashboard",
    kicker: "Entry 03",
    title: "Dashboard",
    body: "Recent research, active theses and alerts in one monochrome control surface.",
  },
]

export default function Home() {
  return (
    <>
      <Splash />
      <TopBar />

      {/* Hero */}
      <section className="relative overflow-hidden border-b border-white/10">
        <div className="absolute inset-0 -z-10">
          <Stage />
          <div className="absolute inset-0 bg-gradient-to-t from-[#050506] via-[#050506]/35 to-[#050506]/70" />
        </div>

        <div className="shell flex min-h-[78vh] flex-col items-center justify-center py-24 text-center">
          <p className="eyebrow mb-6">Adversarial · Evidence-first · Monochrome</p>
          <h1 className="wordmark wordmark-glass display text-[clamp(64px,15vw,190px)]">
            THETA
          </h1>
          <p className="mt-8 max-w-xl text-sm leading-relaxed text-white/55">
            Financial research intelligence. Two opposing analysts debate a
            company, an auditor verifies every claim against SEC filings, and an
            independent judge scores the result.
          </p>
          <div className="mt-10 flex flex-wrap items-center justify-center gap-4">
            <Link href="/discover" className="btn btn-solid">
              Start researching
            </Link>
            <Link href="/theses" className="btn btn-ghost">
              View theses
            </Link>
          </div>
        </div>
      </section>

      {/* Committee */}
      <section className="shell py-24">
        <div className="mb-12 flex items-end justify-between">
          <div>
            <p className="eyebrow mb-3">The Committee</p>
            <h2 className="display text-4xl sm:text-5xl">Four agents. One verdict.</h2>
          </div>
          <span className="tag hidden sm:inline-block">Phase 3</span>
        </div>

        <div className="grid gap-5 sm:grid-cols-2 lg:grid-cols-4">
          {COMMITTEE.map((item) => (
            <article key={item.id} className="card card-glow p-6">
              <span className="mono text-[11px] text-white/30">{item.id}</span>
              <h3 className="mt-6 text-lg font-semibold tracking-tight">
                {item.title}
              </h3>
              <p className="mt-3 text-sm leading-relaxed text-white/45">
                {item.body}
              </p>
            </article>
          ))}
        </div>
      </section>

      {/* Entries */}
      <section className="shell pb-28">
        <div className="hairline mb-12" />
        <div className="grid gap-5 md:grid-cols-2 lg:grid-cols-3">
          {ENTRIES.map((entry) => (
            <Link key={entry.href} href={entry.href} className="card card-glow group p-8">
              <div className="flex items-center justify-between">
                <span className="eyebrow">{entry.kicker}</span>
                <span className="text-white/30 transition-transform duration-300 group-hover:translate-x-1">
                  →
                </span>
              </div>
              <h3 className="display mt-10 text-3xl">{entry.title}</h3>
              <p className="mt-3 max-w-md text-sm leading-relaxed text-white/45">
                {entry.body}
              </p>
            </Link>
          ))}
        </div>
      </section>

      <footer className="border-t border-white/10">
        <div className="shell flex flex-col items-center justify-between gap-3 py-8 text-[10px] uppercase tracking-[0.24em] text-white/30 sm:flex-row">
          <span>THETA · Research Intelligence</span>
          <span>Not investment advice</span>
        </div>
      </footer>
    </>
  )
}
