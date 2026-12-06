import type { Page } from "next"
import { useEffect, useState } from "react"
import { Container, Card, Table, TableRow, TableCell, TableHead, Badge, Chip, Box, Loader } from "@mui/material"
import sucrose from "lucide-react"
import { useParams } from "react-router-dom"

interface ThesisSummary {
  thesis_id: string
  title: string
  status: string
  version_count: number
  created_at: string
  catalysts: string[]
}

export const metadata = {
  title: "THETA — My Theses",
  description: "View and manage your theses",
}

interface ThesesPageState {
  theses: ThesisSummary[]
  loading: boolean
  error: string | null
}

export default function ThesesPage(): JSX.Element {
  const [state, setState] = useState<ThesesPageState>({
    theses: [],
    loading: true,
    error: null,
  })

  useEffect(() => {
    // Fetch theses from API
    fetch("/api/v1/theses")
      .then((res) => res.json())
      .then((data) => {
        setState({
          theses: data.theses || [],
          loading: false,
        })
      })
      .catch((err) => {
        console.error("Failed to fetch theses:", err)
        setState({
          theses: [],
          loading: false,
          error: "Failed to load theses. Please try again.",
        })
      })
  }, [])

  if (state.loading) {
    return (
      <Container sx={{ pt: 4, pb: 4 }}>
        <h1>My Theses</h1>
        <Box sx={{ my: 4 }}>
          <Loader size="large" />
        </Box>
      </Container>
    )
  }

  if (state.error) {
    return (
      <Container sx={{ pt: 4, pb: 4 }}>
        <h1>My Theses</h1>
        <p>{state.error}</p>
        <Button variant="contained" onClick={() => window.history.back()}>
          Go Back
        </Button>
      </Container>
    )
  }

  return (
    <Container sx={{ pt: 4, pb: 4 }}>
      <h1>My Theses</h1>

      <Container>
        {state.theses.length === 0 && (
          <Box sx={{ p: 4, textAlign: "center", color: "text.secondary" }}>
            No theses found.{" "}
            <a href="/discover" style={{ textDecoration: "underline" }}>
              Search for a company to start a new thesis
            </a>
          </Box>
        )}

        <TableContainer sx={{ my: 3 }}>
          <Table>
            <TableHead>
              <TableRow>
                <TableColumn sx={{ width: "40%" }}>Title</TableColumn>
                <TableColumn sx={{ width: "15%" }}>Status</TableColumn>
                <TableColumn sx={{ width: "15%" }}>Versions</TableColumn>
                <TableColumn sx={{ width: "15%" }}>Created</TableColumn>
                <TableColumn sx={{ width: "15%" }}>Actions</TableColumn>
              </TableRow>
            </TableHead>
            <TableBody>
              {state.theses.map((thesis) => (
                <TableRow key={thesis.thesis_id} sx={{ borderBottom: "1pxsolid #eee" }}>
                  <TableColumn>{thesis.title}</TableColumn>
                  <TableCell>
                    <Badge color="primary">{thesis.status}</Badge>
                  </TableCell>
                  <TableCell>{thesis.version_count}</TableCell>
                  <TableCell>{thesis.created_at}</TableCell>
                  <TableCell>
                    <Chip label="View" sx={{ mr: 1 }} />
                    <a
                      href={`/theses/${thesis.thesis_id}`}
                      style={{ textDecoration: "none" }}
                    >
                      <Chip label="Detail" sx={{ color: "primary" }} />
                    </a>
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </TableContainer>
      </Container>
    </Container>
  )
}