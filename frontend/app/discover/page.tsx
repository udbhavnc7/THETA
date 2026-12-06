import type { Page } from "next"

export const metadata = {
  title: "THETA — Company Discovery",
  description: "Search for companies by name or ticker symbol",
}

export default function DiscoverPage(): React.ReactElement {
  return (
    <main className="min-h-screen bg-background p-8">
      <h1 className="text-4xl font-bold mb-6">
        Company Discovery
      </h1>
      <p className="text-lg text-muted-foreground mb-6">
        Search for companies by name or ticker symbol below.
      </p>

      <form
        className="max-w-md space-y-4"
        onSubmit={async (e: React.FormEvent) => {
          e.preventDefault()
          const query = (e.target.querySelector('input') as HTMLInputElement).value
          if (!query.trim()) return
          ;(await import("../components/search/SearchBar")).searchCompanies(query)
        }}>
        <div className="flex">
          <input
            type="text"
            placeholder="Company name or ticker..."
            className="flex-1 rounded-md border border-border px-4 py-3 focus-outline"
            required
          />
          <button
            type="submit"
            className="rounded-md bg-primary-600 px-4 py-3 text-white font-medium transition-colors hover:bg-primary-700">
          Search
          </button>
        </div>
      </form>
    </main>
  )
}