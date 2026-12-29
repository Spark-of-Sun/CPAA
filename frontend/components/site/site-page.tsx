import * as React from "react"
import { MarketingFooter } from "@/components/marketing-footer"
import { MarketingNavbar } from "@/components/marketing-navbar"
import { cn } from "@/lib/utils"

/** Frame shared by every public page. */
export function SiteShell({ children }: { children: React.ReactNode }) {
  return (
    <div className="flex min-h-screen flex-col">
      <MarketingNavbar />
      <main className="flex-1">{children}</main>
      <MarketingFooter />
    </div>
  )
}

export function SitePage({ title, lead, children, className }: { title: string; lead?: React.ReactNode; children: React.ReactNode; className?: string }) {
  return (
    <SiteShell>
      <div className="bg-field relative isolate overflow-hidden text-white">
        <div aria-hidden="true" className="anim-sunrise sun absolute right-6 -bottom-44 -z-10 size-56 lg:right-[4%] lg:-bottom-52 lg:size-[21rem]" />
        <div className="mx-auto max-w-6xl px-5 py-14 sm:px-8 sm:py-20">
          <h1 className="max-w-3xl text-4xl font-bold tracking-tight sm:text-5xl">{title}</h1>
          {lead && <div className="mt-5 max-w-2xl text-lg leading-relaxed text-white/90 [&_a]:text-white [&_a]:underline">{lead}</div>}
        </div>
      </div>
      <div className="mx-auto max-w-6xl px-5 py-14 sm:px-8 sm:py-16">
        <div className={cn("space-y-16", className)}>{children}</div>
      </div>
    </SiteShell>
  )
}

/** Heading on the left, content on the right; stacks on small screens. */
export function SplitSection({ title, lead, children, id }: { title: string; lead?: React.ReactNode; children: React.ReactNode; id?: string }) {
  return (
    <section id={id} className="grid gap-x-12 gap-y-6 border-t pt-10 lg:grid-cols-[minmax(0,1fr)_minmax(0,2fr)]">
      <div>
        <h2 className="text-2xl font-bold tracking-tight">{title}</h2>
        {lead && <p className="text-muted-foreground mt-3 leading-relaxed">{lead}</p>}
      </div>
      <div className="min-w-0">{children}</div>
    </section>
  )
}

/** Name and explanation pairs. */
export function Points({ items, columns = false, className }: { items: { title: string; text: React.ReactNode }[]; columns?: boolean; className?: string }) {
  return (
    <dl className={cn("grid gap-x-10 gap-y-8", columns && "sm:grid-cols-2", className)}>
      {items.map((p) => (
        <div key={p.title}>
          <dt className="font-semibold">{p.title}</dt>
          <dd className="text-muted-foreground mt-1.5 max-w-prose leading-relaxed">{p.text}</dd>
        </div>
      ))}
    </dl>
  )
}

export function CodeBlock({ children, label }: { children: string; label?: string }) {
  return (
    <figure className="min-w-0">
      {label && <figcaption className="text-muted-foreground mb-1.5 text-sm font-medium">{label}</figcaption>}
      <pre tabIndex={0} className="bg-muted overflow-x-auto rounded-lg border p-4 font-mono text-[0.8125rem] leading-relaxed">{children}</pre>
    </figure>
  )
}

/** Plain reading layout for policies. */
export function LegalPage({ title, updated, children }: { title: string; updated: string; children: React.ReactNode }) {
  return (
    <SiteShell>
      <article className="mx-auto max-w-3xl px-5 py-14 sm:px-8 sm:py-20">
        <h1 className="text-4xl font-bold tracking-tight">{title}</h1>
        <p className="text-muted-foreground mt-3">{updated}</p>
        <div className="mt-10 space-y-9 leading-relaxed [&_h2]:mb-2.5 [&_h2]:text-xl [&_h2]:font-semibold [&_h2]:tracking-tight [&_li]:mt-2 [&_li>strong]:font-semibold [&_ul]:list-disc [&_ul]:pl-5">
          {children}
        </div>
      </article>
    </SiteShell>
  )
}
