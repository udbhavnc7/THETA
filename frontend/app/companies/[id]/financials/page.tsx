import type { PageParams, Page } from "next"
import { useEffect, useState } from "react"

export const metadata = {
  title: "THETA — Financial Statements",
  description: "Company financial statements with period toggle",
}

interface FinancialFact {
  metric_name: string
  xbrl_tag: string
  value: number | null
  unit: string | null
  period_start: string | null
  period_end: string | null
  fiscal_year: number | null
  fiscal_quarter: number | null
  restated: boolean
  source_url: string | null
}

interface FinancialData {
  annual: FinancialFact[]
  quarterly: FinancialFact[]
  loading: boolean
  error: string | null
}

export default function FinancialStatementsPage(): React.ReactElement {
  const [data, setData] = useState<FinancialData>({
    annual: [],
    quarterly: [],
    loading: true,
    error: null,
  })
  const [periodType, setPeriodType] = useState<"annual" | "quarterly">("annual")

  useEffect(() => {
    // Placeholder: would fetch /api/v1/companies/{id}/financials
    // For now, show skeleton
    const mockAnnual: FinancialFact[] = [
      {
        metric_name: "Revenues",
        xbrl_tag: "us-gaap/Revenues",
        value: 384454000000,
        unit: "USD",
        period_start: "2023-10-01",
        period_end: "2024-09-30",
        fiscal_year: 2024,
        fiscal_quarter: null,
        restated: false,
        source_url: "https://www.sec.gov/Archives/edgar/data/320193/0000320193-24-000001/index.html",
      },
      {
        metric_name: "Net Income",
        xbrl_tag: "us-gaap/NetIncome",
        value: 97024000000,
        unit: "USD",
        period_start: "2023-10-01",
        period_end: "2024-09-30",
        fiscal_year: 2024,
        fiscal_quarter: null,
        restated: false,
        source_url: "https://www.sec.gov/Archives/edgar/data/320193/0000320193-24-000001/index.html",
      },
    ]

    const mockQuarterly: FinancialFact[] = [
      {
        metric_name: "Revenues",
        xbrl_tag: "us-gaap/Revenues",
        value: 94681000000,
        unit: "USD",
        period_start: "2024-04-01",
        period_end: "2024-06-30",
        fiscal_year: 2024,
        fiscal_quarter: 2,
        restated: false,
        source_url: "https://www.sec.gov/Archives/edgar/data/320193/0000320193-24-000001/index.html",
      },
    ]

    setData({
      annual: mockAnnual,
      quarterly: mockQuarterly,
      loading: false,
      error: null,
    })
  }, [periodType])

  return (
    <main className="min-h-screen bg-background p-8">
      <h1 className="text-4xl font-bold mb-6">
        Financial Statements
      </h1>

      <div className="grid grid-cols-2 gap-4 mb-6">
        <button
          onClick={() => setPeriodType("annual")}
          className={`
            rounded-md px-4 py-2 text-sm font-medium ${periodType === "annual"
              ? "bg-primary-600 text-white hover:bg-primary-700"
              : "bg-background text-primary-600 hover:bg-primary-100"}
          `}
        >
          Annual
        </button>
        <button
          onClick={() => setPeriodType("quarterly")}
          className={`
            rounded-md px-4 py-2 text-sm font-medium ${periodType === "quarterly"
              ? "bg-primary-600 text-white hover:bg-primary-700"
              : "bg-background text-primary-600 hover:bg-primary-100"}
          `}
        >
          Quarterly
        </button>
      </div>

      {data.loading && (
        <div className="animate-pulse rounded-md h-64 bg-border mb-6">
          </div>
        )}

        {data.error && (
          <div className="bg-red-100 text-red-800 p-4 rounded-md mb-6">
            <p>Error loading financial data: {data.error}</p>
          </div>
        )}

        {!data.loading && periodType === "annual" && data.annual.length === 0 && (
          <p className="text-muted-foreground mb-4">
            No annual financial data available.
          </p>
        )}

        {!data.loading && periodType === "quarterly" && data.quarterly.length === 0 && (
          <p className="text-muted-foreground mb-4">
            No quarterly financial data available.
          </p>
        )}

        <div className="overflow-x-auto rounded-md shadow-sm mb-8">
          <table className="w-full">
            <thead>
              <tr>
                <th className="left text-left px-4 py-3 font-medium text-xs text-muted-foreground border-b">
                  Metric
                </th>
                <th className="left text-left px-4 py-3 font-medium text-xs text-muted-foreground border-b">
                  Value
                </th>
                <th className="left text-left px-4 py-3 font-medium text-xs text-muted-foreground border-b">
                  Unit
                </th>
                <th className="left text-left px-4 py-3 font-medium text-xs text-muted-foreground border-b">
                  Period
                </th>
                <th className="left text-left px-4 py-3 font-medium text-xs text-muted-foreground border-b">
                  Fiscal Qtr
                </th>
                <th className="left text-left px-4 py-3 font-medium text-xs text-muted-foreground border-b">
                  Restated
                </th>
              </tr>
            </thead>
            <tbody>
              {periodType === "annual"
                ? data.annual.map((fact, i) => (
                    <tr key={i} className="border-b hover:bg-background/50">
                      <td className="p-4 font-medium">{fact.metric_name}</td>
                      <td className="p-4">
                        {fact.value !== null ? `$${fact.value.toLocaleString()}` : "N/A"}
                      </td>
                      <td className="p-4">{fact.unit ?? "—"}</td>
                      <td className="p-4">
                        {fact.period_start && fact.period_end
                          ? `${fact.period_start} - ${fact.period_end}`
                          : "N/A"}
                      </td>
                      <td className="p-4">{fact.fiscal_quarter ?? "—"}</td>
                      <td className="p-4">
                        {fact.restated
                          ? <span className="text-red-600">Yes</span>
                          : <span className="text-green-600">No</span>}
                      </td>
                    </tr>
                  ))
                : data.quarterly.map((fact, i) => (
                    <tr key={i} className="border-b hover:bg-background/50">
                      <td className="p-4 font-medium">{fact.metric_name}</td>
                      <td className="p-4">
                        {fact.value !== null ? `$${fact.value.toLocaleString()}` : "N/A"}
                      </td>
                      <td className="p-4">{fact.unit ?? "—"}</td>
                      <td className="p-4">
                        {fact.period_start && fact.period_end}
                          ? `${fact.period_start} - ${fact.period_end}`
                          : "N/A"}
                      </td>
                      <td className="p-4">{fact.fiscal_quarter ?? "—"}</td>
                      <td className="p-4">
                        {fact.restated
                          ? <span className="text-red-600">Yes</span>
                          : <span className="text-green-600">No</span>}
                      </td>
                    </tr>
                  ))}
            </tbody>
          </table>
        </div>
      </div>
    </main>
  )
}