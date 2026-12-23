"use client"

import { useEffect, useState } from "react"
import Link from "next/link"
import { ChevronDown } from "lucide-react"
import { SitePage } from "@/components/site/site-page"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { GUIDES } from "./guides"

export default function HelpPage() {
  const [query, setQuery] = useState("")
  const q = query.toLowerCase().trim()
  const guides = GUIDES.filter((g) => [g.title, g.summary, ...g.steps.flatMap((s) => [s.title, s.text])].some((t) => t.toLowerCase().includes(q)))

  // Links such as /help#gmail-radar open that guide
  useEffect(() => {
    const target = document.getElementById(window.location.hash.slice(1))
    if (target instanceof HTMLDetailsElement) {
      target.open = true
      target.scrollIntoView()
    }
  }, [])

  return (
    <SitePage title="Help" lead="Step-by-step guides for setting up Kai and fixing common problems." className="space-y-10">
      <Input type="search" aria-label="Search guides" placeholder="Search, for example “code” or “Gmail”" value={query}
        onChange={(e) => setQuery(e.target.value)} className="h-11 max-w-xl" />

      {guides.length === 0 ? (
        <div>
          <p>No guides match “{query.trim()}”.</p>
          <Button variant="outline" size="sm" className="mt-3" onClick={() => setQuery("")}>Clear search</Button>
        </div>
      ) : (
        <div className="divide-y border-y">
          {guides.map((g) => (
            <details key={g.id} id={g.id} className="group">
              <summary className="flex cursor-pointer list-none items-center justify-between gap-6 py-6 [&::-webkit-details-marker]:hidden">
                <span>
                  <span className="block text-xl font-semibold tracking-tight">{g.title}</span>
                  <span className="text-muted-foreground mt-1 block">{g.summary}</span>
                </span>
                <ChevronDown aria-hidden="true" className="text-muted-foreground size-5 shrink-0 transition-transform group-open:rotate-180" />
              </summary>
              <ol className="space-y-7 pt-2 pb-10">
                {g.steps.map((s, i) => (
                  <li key={s.title} className="flex gap-4">
                    <span aria-hidden="true" className="bg-secondary flex size-7 shrink-0 items-center justify-center rounded-full text-sm font-semibold">{i + 1}</span>
                    <div className="min-w-0 max-w-prose">
                      <p className="font-semibold">{s.title}</p>
                      <p className="text-muted-foreground mt-1 leading-relaxed break-words">{s.text}</p>
                      {s.example && <p className="bg-bubble mt-3 w-fit rounded-2xl rounded-bl-sm px-4 py-2.5">{s.example}</p>}
                      {s.note && <p className="bg-attention text-attention-foreground mt-3 w-fit rounded-md px-3 py-2 text-sm">{s.note}</p>}
                      {s.link && <Button asChild variant="outline" size="sm" className="mt-3"><Link href={s.link.href}>{s.link.label}</Link></Button>}
                    </div>
                  </li>
                ))}
              </ol>
            </details>
          ))}
        </div>
      )}

      <p className="text-lg">Still stuck? <Link href="/contact" className="text-primary font-semibold underline underline-offset-4">Contact us</Link></p>
    </SitePage>
  )
}
