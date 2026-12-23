"use client"

import { useCallback, useEffect, useState } from "react"
import { api, AuditEntry } from "@/lib/api"
import { useGuest } from "@/contexts/guest-context"
import { Button } from "@/components/ui/button"
import { Badge } from "@/components/ui/badge"
import { History, Loader2 } from "lucide-react"

const PAGE = 50
const LABELS: Record<string, string> = {
  login: "Signed in",
  logout: "Signed out",
  "whatsapp.link": "Linked WhatsApp",
  "whatsapp.unlink": "Unlinked WhatsApp",
  "tool.connect": "Started connecting an app",
  "tool.disconnect": "Disconnected an app",
  "memory.delete": "Deleted a memory",
  "memory.delete_all": "Deleted all memories",
  "knowledge.add": "Added a knowledge note",
  "knowledge.delete": "Deleted a knowledge note",
  "history.delete": "Deleted chat history",
  "alert.urgent": "Urgent alert",
}
const OUTCOMES: Record<string, { text: string; style: string }> = {
  success: { text: "Done", style: "bg-emerald-500/10 text-emerald-700 dark:text-emerald-400" },
  failed: { text: "Failed", style: "bg-red-500/10 text-red-700 dark:text-red-400" },
  held: { text: "Asked for approval", style: "bg-amber-500/10 text-amber-700 dark:text-amber-400" },
  cancelled: { text: "Cancelled", style: "bg-muted text-muted-foreground" },
}

/** "agent.GMAIL_SEND_EMAIL" -> "Gmail: send email" */
function describe(e: AuditEntry) {
  if (LABELS[e.action]) return LABELS[e.action]
  const [app, ...words] = e.action.replace(/^agent\./, "").split("_")
  const name = { GOOGLECALENDAR: "Google Calendar", GOOGLEDRIVE: "Google Drive" }[app] ?? app[0] + app.slice(1).toLowerCase()
  return words.length ? `${name}: ${words.join(" ").toLowerCase()}` : name
}

export default function ActivityPage() {
  const { isGuest } = useGuest()
  const [entries, setEntries] = useState<AuditEntry[]>([])
  const [loading, setLoading] = useState(true)
  const [failed, setFailed] = useState(false)
  const [more, setMore] = useState(false)

  const load = useCallback(async (before?: number) => {
    setLoading(true)
    try {
      const res = await api.getAuditLog(before)
      if (!res.ok) throw new Error()
      const rows: AuditEntry[] = (await res.json()).entries
      setEntries((old) => (before ? [...old, ...rows] : rows))
      setMore(rows.length === PAGE)
      setFailed(false)
    } catch {
      setFailed(true)
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    if (isGuest) setLoading(false)
    else load()
  }, [isGuest, load])

  return (
    <div className="max-w-3xl space-y-6">
      <div>
        <h1 className="text-3xl font-extrabold tracking-tight">Activity</h1>
        <p className="text-muted-foreground mt-1 text-sm">
          What Kai has done for you, plus changes to your account. Message contents are never recorded here.
        </p>
      </div>

      {entries.length > 0 && (
        <ul className="rounded-2xl border border-border/70 bg-card/40 divide-y divide-border/60">
          {entries.map((e) => {
            const outcome = OUTCOMES[e.outcome] ?? { text: e.outcome, style: "" }
            return (
              <li key={e.id} className="flex items-center justify-between gap-4 p-4 text-sm">
                <div className="min-w-0">
                  <p className="font-medium break-words">
                    {describe(e)}
                    {e.target && e.action.startsWith("tool.") && <span className="text-muted-foreground font-normal"> ({e.target})</span>}
                  </p>
                  <time dateTime={e.created_at} className="text-xs text-muted-foreground">{new Date(e.created_at).toLocaleString()}</time>
                </div>
                <Badge variant="secondary" className={outcome.style}>{outcome.text}</Badge>
              </li>
            )
          })}
        </ul>
      )}

      {loading ? (
        <div className="flex h-24 items-center justify-center"><Loader2 className="size-6 animate-spin text-muted-foreground" /></div>
      ) : failed ? (
        <div className="rounded-2xl border border-border p-8 text-center text-sm text-muted-foreground space-y-3">
          <p>Your activity couldn&apos;t be loaded.</p>
          <Button variant="outline" size="sm" onClick={() => load(entries.at(-1)?.id)}>Try again</Button>
        </div>
      ) : entries.length === 0 ? (
        <div className="rounded-2xl border border-dashed border-border p-10 text-center text-sm text-muted-foreground">
          <History className="size-6 mx-auto mb-2" />
          {isGuest ? "Sign in to see your activity." : "Nothing yet. Actions will show up here as they happen."}
        </div>
      ) : more && (
        <Button variant="outline" onClick={() => load(entries.at(-1)?.id)}>Show older</Button>
      )}
    </div>
  )
}
