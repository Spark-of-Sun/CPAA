"use client"

import { useState } from "react"
import Link from "next/link"
import { usePathname } from "next/navigation"
import { Menu, X } from "lucide-react"
import { api } from "@/lib/api"
import { useSignedIn } from "@/hooks/use-signed-in"
import { BrandMark } from "@/components/brand"
import { ThemeToggle } from "@/components/theme-toggle"
import { Button } from "@/components/ui/button"
import { cn } from "@/lib/utils"

const LINKS = [
  { href: "/security", label: "Security" },
  { href: "/docs", label: "Docs" },
  { href: "/help", label: "Help" },
  { href: "/about", label: "About" },
]

export function MarketingNavbar() {
  const signedIn = useSignedIn()
  const pathname = usePathname()
  const [open, setOpen] = useState(false)
  const links = (className: string) => LINKS.map((l) => (
    <Link key={l.href} href={l.href} aria-current={pathname === l.href ? "page" : undefined} onClick={() => setOpen(false)}
      className={cn("hover:text-foreground rounded-md font-medium", pathname === l.href ? "text-foreground" : "text-muted-foreground", className)}>
      {l.label}
    </Link>
  ))

  return (
    <header className="bg-background sticky top-0 z-50 border-b">
      <div className="mx-auto flex h-16 max-w-6xl items-center gap-8 px-5 sm:px-8">
        <Link href="/" className="flex items-center gap-2.5 text-lg font-bold tracking-tight"><BrandMark /> CPAA</Link>
        <nav aria-label="Main" className="hidden gap-6 text-[0.9375rem] md:flex">{links("")}</nav>
        <div className="ml-auto flex items-center gap-1.5">
          <ThemeToggle />
          {signedIn ? (
            <Button asChild><Link href="/dashboard">Open dashboard</Link></Button>
          ) : (
            <>
              <Button asChild variant="ghost" className="hidden md:inline-flex"><Link href="/dashboard">Look around</Link></Button>
              <Button asChild><a href={api.login()}>Sign in</a></Button>
            </>
          )}
          <Button variant="ghost" size="icon" className="md:hidden" aria-expanded={open} aria-controls="mobile-menu"
            aria-label={open ? "Close menu" : "Open menu"} onClick={() => setOpen(!open)}>
            {open ? <X /> : <Menu />}
          </Button>
        </div>
      </div>
      {open && (
        <nav id="mobile-menu" aria-label="Main" className="flex flex-col border-t px-5 py-3 md:hidden">
          {links("py-3")}
          {!signedIn && <Link href="/dashboard" className="text-muted-foreground py-3 font-medium">Look around as a guest</Link>}
        </nav>
      )}
    </header>
  )
}
