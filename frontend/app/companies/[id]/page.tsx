import type { PageParams, Page } from "next"
import { useEffect, useState } from "react"

export const metadata = {
  title: "THETA — Company Overview",
  description: "Company profile and financial data",
}

interface CompanyProfile {
  id: string
  cik: string
  name: string
  sector: string | null
  industry: string | null
  hq: string | null
  exchange: string | null
  ticker: string | null
  created_at: string
}

export default function CompanyProfilePage(): React.ReactElement {
  // In a real app, we'd read the company_id from URL params
  // and fetch data from the API. For now, show a placeholder.
  const [company, setCompany] = useState<CompanyProfile | null>(null)

  useEffect(() => {
    // Placeholder: would fetch /api/v1/companies/{id}
    const mockCompany: CompanyProfile = {
      id: "1",
      cik: "0000320193",
      name: "Apple Inc.",
      sector: "Technology",
      industry: "Consumer Electronics",
      hq: "Cupertino, CA",
      exchange: "NASDAQ",
      ticker: "AAPL",
      created_at: new Date().toISOString(),
    }
    setCompany(mockCompany)
  }, [])

  if (!company) {
    return (
      <main className="min-h-screen bg-background p-8">
        <h1 className="text-4xl font-bold mb-6">
          Company Overview
        </h1>
        <p className="text-lg text-muted-foreground">
          Loading company profile...
        </p>
      </main>
    )
  }

  return (
    <main className="min-h-screen bg-background p-8">
      <h1 className="text-4xl font-bold mb-8">
        {company.name}
      </h1>

      <div className="grid grid-cols-2 gap-6 mb-8">
        <div>
          <h2 className="text-xl font-medium mb-4">Profile</h2>
          <dl className="space-y-2">
            <dt className="font-medium">Ticker</dt>
            <dd>{company.ticker ?? "N/A"}</dd>

            <dt className="font-medium">CIK</dt>
            <dd>{company.cik}</dd>

            <dt className="font-medium">Sector</dt>
            <dd>{company.sector ?? "N/A"}</dd>

            <dt className="font-medium">Industry</dt>
            <dd>{company.industry ?? "N/A"}</dd>

            <dt className="font-medium">HQ</dt>
            <dd>{company.hq ?? "N/A"}</dd>

            <dt className="font-medium">Exchange</dt>
            <dd>{company.exchange ?? "N/A"}</dd>
          </dl>
        </div>

        <div>
          <h2 className="text-xl font-medium mb-4">Metadata</h2>
          <dl className="space-y-2">
            <dt className="font-medium">Created At</dt>
            <dd>{new Date(company.created_at).toLocaleDateString()}</dd>
          </dl>
        </div>
      </div>

      <div>
        <h2 className="text-xl font-medium mb-4">Actions</h2>
        <p className="text-muted-foreground mb-4">
          View financial statements, filings, or start a research analysis.
        </div>
        <div className="grid grid-cols-2 gap-2 mt-4">
          <a
            href="/companies/[id]/financials"
            className="rounded-md bg-primary-600 px-4 py-2 text-white font-medium hover:bg-primary-700 transition-colors">
            Financial Statements
          </a>
          <a
            href="/companies/[id]/filings"
            className="rounded-md bg-secondary-600 px-4 py-2 text-white font-medium hover:bg-secondary-700 transition-colors">
            Filing Explorer
          </a>
          <a
            href="/debate/[analysisId]"
            className="rounded-md bg-accent-600 px-4 py-2 text-white font-medium hover:bg-accent-700 transition-colors">
            Start Research
          </a>
        </div>
      </div>
    </main>
  )
}