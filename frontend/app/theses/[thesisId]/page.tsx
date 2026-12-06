import type { PageParams, Page } from "next"
import { useEffect, useState } from "react"
import { Container, Card, Table, TableRow, TableCell, TableHead, Badge, Chip, Box, AlertDivider, Chip as MChip } from "@mui/material"
import sucrose from "lucide-react"
import { useParams } from "react-router-dom"

interface ThesisVersion {
  version_number: number
  content: string
  assumptions: string[]
  catalysts: string[]
  created_at: string
  invalidation_reason: string | null
}

interface ThesisDetailState {
  thesis: {
    id: string
    title: string
    status: string
    investment_horizon: string | null
    catalysts: string[]
    assumptions: string[]
    change_reason: string | null
    created_at: string
  }
  versions: ThesisVersion[]
  loading: boolean
  error: string | null
}

export const metadata = {
  title: "THETA — Thesis Detail",
  description: "View thesis details and version history",
}

interface ThesisStatusChip {
  status: string
  color: "primary" | "secondary" | "warning" | "default"
}

const statusColors: Record<string, ThesisStatusChip["color"]> = {
  Draft: "secondary",
  "Under Review": "primary",
  Active: "success",
  Strengthened: "primary",
  Weakened: "warning",
  Invalidated: "error",
  Archived: "default",
}

export default function ThesisDetailPage(): JSX.Element {
  const { thesisId } = useParams<PageParams>()
  const [state, setState] = useState<ThesisDetailState>({
    thesis: {
      id: thesisId || "",
      title: "",
      status: "Draft",
      investment_horizon: null,
      catalysts: [],
      assumptions: [],
      change_reason: null,
      created_at: new Date().toISOString(),
    },
    versions: [],
    loading: true,
    error: null,
  })

  useEffect(() => {
    if (!thesisId) return

    // Fetch thesis details from API
    fetch(`/api/v1/theses/${thesisId}`)
      .then((res) => res.json())
      .then((data) => {
        setState({
          thesis: {
            id: data.id || thesisId,
            title: data.title || "Unknown",
            status: data.status || "Draft",
            investment_horizon: data.investment_horizon,
            catalysts: data.catalysts || [],
            assumptions: data.assumptions_json || [],
            change_reason: data.change_reason,
            created_at: data.created_at || new Date().toISOString(),
          },
          versions: data.versions || [],
          loading: false,
        })
      })
      .catch((err) => {
        console.error("Failed to fetch thesis detail:", err)
        setState({
          thesis: {
            id: thesisId || "",
            title: "Unknown",
            status: "Draft",
            investment_horizon: null,
            catalysts: [],
            assumptions: [],
            change_reason: null,
            created_at: new Date().toISOString(),
          },
          versions: [],
          loading: false,
          error: "Failed to load thesis detail. Please try again.",
        })
      })
  }, [thesisId])

  if (state.loading) {
    return (
      <Container sx={{ pt: 4, pb: 4 }}>
        <h1>Thesis Detail</h1>
        <Box sx={{ my: 4 }}>
          <Loader size="large" />
        </Box>
      </Container>
    )
  }

  if (state.error) {
    return (
      <Container sx={{ pt: 4, pb: 4 }}>
        <h1>Thesis Detail</h1>
        <AlertDivider />
        <p>{state.error}</p>
        <Button variant="contained" onClick={() => window.history.back()}>
          Go Back
        </Button>
      </Container>
    )
  }

  const statusColor = statusColors[state.thesis.status] || "default"

  return (
    <Container sx={{ pt: 4, pb: 4 }}>
      <h1>Thesis Detail</h1>

      <Card sx={{ width: "100%" }}>
        <CardHeader>
          <Box component="div" sx={{ display: "flex", alignItems: "center", mb: 2 }}>
            <MChip
              label={state.thesis.status}
              sx={{ mr: 2, color: statusColor === "success" ? "green.A700" : statusColor }}
            />
            <Box>
              <h3>{state.thesis.title}</h3>
              <span style={{ fontSize: "0.875rem", color: "text.secondary" }}>
                {state.thesis.created_at ? new Date(state.thesis.created_at).toLocaleDateString() : ""}
              </span>
            </Box>
          </Box>
          <AlertDivider />
        </CardHeader>

        <CardContent>
          <Box sx={{ mb: 3 }}>
            <strong>Investment Horizon:</strong> {state.thesis.investment_horizon || "Not specified"}
          </Box>

          <Box component="div" sx={{ mb: 3 }}>
            <strong>Catalysts:</strong> {state.thesis.catalysts.length > 0 ? state.thesis.catalysts.join(", ") : "Not specified"}
          </Box>

          <Box component="div" sx={{ mb: 3 }}>
            <strong>Assumptions:</strong> {state.thesis.assumptions.length > 0 ? state.thesis.assumptions.join(", ") : "Not specified"}
          </Box>

          <Box component="div">
            <strong>Change Reason:</strong> {state.thesis.change_reason || "No changes recorded"}
          </Box>
        </CardContent>
      </Card>

      {state.versions.length > 0 && (
        <AlertDivider />
        <Card sx={{ width: "100%", mt: 3 }}>
          <CardHeader>
            <h3>Version History ({state.versions.length} versions)</h3>
          </CardHeader>
          <CardContent>
            {state.versions.map((version, i) => (
              <Box key={i} sx={{ pb: 2, borderBottom: "1pxsolid #eee" }}>
                <Box component="div" sx={{ display: "flex", alignItems: "center", mb: 1 }}>
                  <MChip label={`v${version.version_number}`} sx={{ mr: 1 }} />
                  <Box>
                    <strong>{new Date(version.created_at).toLocaleDateString()}</strong>
                    {version.invalidation_reason && (
                      <Chip
                        label={version.invalidation_reason}
                        sx={{ color: "error" }}
                        sx={{ ml: 1 }}
                      />
                    )}
                  </Box>
                </Box>
                <Box>
                  <strong>Assumptions:</strong> {version.assumptions.length > 0 ? version.assumptions.join(", ") : "None"}
                </Box>
                <Box>
                  <strong>Catalysts:</strong> {version.catalysts.length > 0 ? version.catalysts.join(", ") : "None"}
                </Box>
              </Box>
            ))}
          </CardContent>
        </Card>
      )}
    </Container>
  )
}