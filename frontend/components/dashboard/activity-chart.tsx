"use client"

import type { CSSProperties } from "react"
import type { AuditEntry } from "@/lib/api"
import { cn } from "@/lib/utils"

const DAYS = 7
const dayKey = (d: Date) => `${d.getFullYear()}-${d.getMonth()}-${d.getDate()}`

/** What Kai did on each of the last seven days. `limit` is how many entries were asked for: if that
    many came back, older days may be incomplete and are left out. */
export function ActivityChart({ entries, limit }: { entries: AuditEntry[]; limit: number }) {
  const today = new Date()
  let days = Array.from({ length: DAYS }, (_, i) => new Date(today.getFullYear(), today.getMonth(), today.getDate() - (DAYS - 1 - i)))
  if (entries.length >= limit) {
    const oldest = new Date(entries[entries.length - 1].created_at)
    days = days.filter((d) => d > oldest)
  }
  const agent = entries.filter((e) => e.action.startsWith("agent.") || e.action.startsWith("alert."))
  const rows = days.map((d) => {
    const of = agent.filter((e) => dayKey(new Date(e.created_at)) === dayKey(d))
    const asked = of.filter((e) => e.outcome === "held").length
    return { day: d, asked, done: of.length - asked }
  })
  const max = Math.max(4, ...rows.map((r) => r.asked + r.done))
  const total = rows.reduce((n, r) => n + r.asked + r.done, 0)

  return (
    <figure className="bg-card rounded-xl border p-5">
      <ol className="flex h-40 items-end gap-2 sm:gap-4">
        {rows.map((r, i) => {
          const name = r.day.toLocaleDateString(undefined, { weekday: "long" })
          return (
            <li key={i} title={`${name}: ${r.done} done, ${r.asked} asked for approval`} className="flex h-full min-w-0 flex-1 flex-col justify-end">
              <span className="sr-only">{name}: {r.done} done, {r.asked} asked for approval</span>
              <span aria-hidden="true" className="mb-1 text-center text-sm font-semibold">{r.done + r.asked || ""}</span>
              <span aria-hidden="true" style={{ "--i": i, height: `${((r.done + r.asked) / max) * 72}%` } as CSSProperties}
                className={cn("anim-grow-y flex min-h-1 flex-col overflow-hidden rounded-t-md", r.done + r.asked === 0 && "bg-secondary")}>
                {r.asked > 0 && <span className="bg-chart-2" style={{ flexGrow: r.asked }} />}
                {r.done > 0 && <span className="bg-foreground fill-ink" style={{ flexGrow: r.done }} />}
              </span>
              <span aria-hidden="true" className={cn("mt-2 text-center text-xs", i === rows.length - 1 ? "font-semibold" : "text-muted-foreground")}>
                {i === rows.length - 1 ? "Today" : r.day.toLocaleDateString(undefined, { weekday: "short" })}
              </span>
            </li>
          )
        })}
      </ol>
      <figcaption className="text-muted-foreground mt-4 flex flex-wrap gap-x-5 gap-y-1 border-t pt-3 text-sm">
        <span className="flex items-center gap-2"><span className="bg-foreground size-2.5 rounded-sm" /> Done</span>
        <span className="flex items-center gap-2"><span className="bg-chart-2 size-2.5 rounded-sm" /> Asked for your approval</span>
        {total === 0 && <span>Nothing this week yet.</span>}
      </figcaption>
    </figure>
  )
}
