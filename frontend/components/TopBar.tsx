import Link from "next/link"

const LINKS = [
  { href: "/dashboard", label: "Dashboard" },
  { href: "/discover", label: "Discover" },
  { href: "/theses", label: "Theses" },
  { href: "/watchlists", label: "Monitor" },
  { href: "/evaluation", label: "Evaluate" },
  { href: "/settings", label: "Settings" },
]

export default function TopBar() {
  return (
    <header className="topbar">
      <div className="shell flex items-center justify-between py-4">
        <Link href="/" className="flex items-center gap-3">
          <span className="text-[13px] font-black tracking-[0.32em]">THETA</span>
          <span className="hidden h-3 w-px bg-white/20 sm:block" />
          <span className="hidden text-[10px] uppercase tracking-[0.24em] text-white/40 sm:block">
            Research Intelligence
          </span>
        </Link>
        <nav className="flex items-center gap-8">
          {LINKS.map((link) => (
            <Link key={link.href} href={link.href} className="nav-link">
              {link.label}
            </Link>
          ))}
        </nav>
      </div>
    </header>
  )
}
