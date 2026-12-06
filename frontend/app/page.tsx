import type { Page } from "next"

export const metadata: Metadata = {
  title: "THETA — Financial Research Intelligence",
  description: "Evidence-first financial research intelligence platform",
}

export default function Home(): React.ReactElement {
  return (
    <main className="min-h-screen bg-background p-8">
      <h1 className="text-4xl font-bold mb-6">
        THETA — Financial Research Intelligence Platform
      </h1>
      <p className="text-lg text-muted-foreground">
        Evidence-first investment research platform.  SEC EDGAR ingestion,
        adversarial AI debate, and investment thesis management.
      </p>
      <div className="mt-8 grid grid-cols-2 gap-4">
        <a
          href="/discover"
          className="group inline-block rounded-md bg-primary-600 px-4 py-2 text-white font-medium group-hover:bg-primary-700 transition-colors">
          Discover Companies
        </a>
        <a
          href="/auth/register"
          className="group inline-block rounded-md bg-secondary-600 px-4 py-2 text-white font-medium group-hover:bg-secondary-700 transition-colors">
          Register
        </a>
      </div>
    </main>
  )
}