import type { PageParams, Page } from "next"
import { useEffect, useState } from "react"

export const metadata = {
  title: "THETA — Filing Explorer",
  description: "Company filing list with section navigation",
}

interface FilingEntry {
  id: string
  accession_number: string
  form_type: string
  filing_date: string
  period_of_report: string | null
  document_url: string | null
}

interface FilingSections {
  sections: Array<{
    section_name: string
    item_number: string
    text: string
    word_count: number
  }>
  loading: boolean
  error: string | null
}

export default function FilingExplorerPage(): React.ReactElement {
  const [filings, setFilings] = useState<FilingEntry[]>([])
  const [selectedFiling, setSelectedFiling] = useState<FilingEntry | null>(null)
  const [sections, setSections] = useState<FilingSections>({
    sections: [],
    loading: false,
    error: null,
  })

  useEffect(() => {
    // Placeholder: would fetch /api/v1/companies/{id}/filings
    const mockFilings: FilingEntry[] = [
      {
        id: "1",
        accession_number: "0000320193-23-000172",
        form_type: "10-K",
        filing_date: "2023-08-08",
        period_of_report: "2023-09-30",
        document_url: "https://www.sec.gov/Archives/edgar/data/320193/0000320193-23-000172/aapl-202310k.htm",
      },
      {
        id: "2",
        accession_number: "0000320193-23-000086",
        form_type: "10-Q",
        filing_date: "2023-05-04",
        period_of_report: "2023-03-31",
        document_url: "https://www.sec.gov/Archives/edgar/data/320193/0000320193-23-000086/aapl-202305q.htm",
      },
    ]

    setFilings(mockFilings)
  }, [])

  useEffect(() => {
    if (!selectedFiling) return

    // Placeholder: would fetch /filings/{filing_id}/sections
    const mockSections = {
      sections: [
        {
          section_name: "Business",
          item_number: "1",
          text: "Apple Inc. designs, develops, and sells consumer computer software and hardware products....",
          word_count: 1245,
        },
        {
          section_name: "Risk Factors",
          item_number: "1A",
          text: "Our business is subject to numerous risks including competition, regulatory changes, and technological disruption....",
          word_count: 892,
        },
        {
          section_name: "MD&A",
          item_number: "7",
          text: "Management's Discussion and Analysis of Financial Condition and Results of Operations....",
          word_count: 673,
        },
      ],
      loading: false,
      error: null,
    }

    setSections(mockSections)
  }, [selectedFiling])

  return (
    <main className="min-h-screen bg-background p-8">
      <h1 className="text-4xl font-bold mb-8">
        Filing Explorer
      </h1>

      {filings.length === 0 && (
        <p className="text-muted-foreground mb-4">
          No filings found.  Run ingestion to populate the filing database.
        </p>
      )}

      <div className="grid grid-cols-1 md:grid-cols-2 gap-4 mb-8">
        {filings.map((filing) => (
          <div
            key={filing.id}
            onClick={() => setSelectedFiling(filing)}
            className={`
              rounded-md border ${selectedFiling?.id === filing.id
                ? "border-primary-600"
                : "border-border"}
              hover:border-primary-300 transition-colors cursor-pointer
            `}
          >
            <div className="p-4">
              <h3 className="font-medium truncate">{filing.form_type}</h3>
              <p className="text-sm text-muted-foreground line-clamp-2">
                {filing.accession_number}
              </p>
              <p className="text-xs text-muted-foreground">
                {new Date(filing.filing_date).toLocaleDateString()} •
                {filing.period_of_report || "N/A"}
              </p>
            </div>
          </div>
        ))}
      </div>

      {selectedFiling && (
        <div className="border-t pt-8 mb-8">
          <h2 className="text-xl font-bold mb-6">
            {selectedFiling.form_type} — {selectedFiling.accession_number}
          </h2>

          {sections.loading && (
            <div className="animate-pulse rounded-md h-64 bg-border mb-6">
            </div>
          )}

          {sections.error && (
            <div className="bg-red-100 text-red-800 p-4 rounded-md mb-6">
              <p>Error loading sections: {sections.error}</p>
            </div>
          )}

          {!sections.loading && sections.sections.length > 0 && (
            <div className="space-y-4">
              {sections.sections.map((section) => (
                <details key={section.section_name} className="border rounded-md">
                  <summary>
                    <div className="flex justify-between items-center p-3">
                      <span className="font-medium">{section.section_name} {section.item_number}</span>
                      <span className="text-xs text-muted-foreground">
                        {section.word_count} words
                      </span>
                    </div>
                  </summary>
                  <p className="p-4 text-sm leading-relaxed">
                    {section.text.substring(0, 500)}{section.text.length > 500 ? "..." : ""}
                  </p>
                </details>
              ))}
            </div>
          )}

          {!sections.loading && sections.sections.length === 0 && (
            <p className="text-muted-foreground">
              No sections found for this filing.
            </p>
          )}
        </div>
      )}

      <div>
        <p className="text-muted-foreground mb-4">
          Use the section navigation above to explore filing content.  Select a
          filing from the list to view its breakdown.
        </p>
      </div>
    </main>
  )
}