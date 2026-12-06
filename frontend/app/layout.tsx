import "./styles/globals.css"
import type { Metadata } from "next"
import { ReactNode } from "react"

export const metadata: Metadata = {
  title: "THETA — Financial Research Intelligence",
  description: "Evidence-first financial research intelligence platform",
}

type LayoutProps = {
  children: ReactNode
}

export function Layout({ children }: LayoutProps) {
  return <div>{children}</div>
}

export default function RootLayout({ children }: LayoutProps) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  )
}