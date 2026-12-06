import "../styles/globals.css"
import type { Metadata, Viewport } from "next"
import type { ReactNode } from "react"

export const metadata: Metadata = {
  title: "THETA — Financial Research Intelligence",
  description:
    "Evidence-first financial research: SEC EDGAR ingestion, adversarial AI debate, and investment thesis management.",
}

export const viewport: Viewport = {
  themeColor: "#050506",
  colorScheme: "dark",
}

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="en">
      <body className="grain min-h-screen bg-[#050506] text-[#f4f4f2] antialiased">
        {children}
      </body>
    </html>
  )
}
