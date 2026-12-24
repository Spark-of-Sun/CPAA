"use client"

import { useCallback, useEffect, useState } from "react"
import { api, AuditEntry } from "@/lib/api"
import { useRemembered } from "@/lib/remember"
import { describeAudit, outcomeOf } from "@/lib/audit"
import { useGuest } from "@/contexts/guest-context"
import { EmptyState, ErrorState, Loading, PageHeader, RowList, Status } from "@/components/dashboard/page"
import { Button } from "@/components/ui/button"
import { History } from "lucide-react"

const PAGE = 50

export default function ActivityPage() {
  const { isGuest } = useGuest()
  const [entries, setEntries] = useRemembered<AuditEntry[]>("activity", [])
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
  }, [setEntries])

  useEffect(() => {
    if (isGuest) setLoading(false)
    else load()
  }, [isGuest, load])

  return (
    <div className="max-w-3xl space-y-8">
      <PageHeader title="Activity" description="What Kai has done for you, plus changes to your account. Message contents are never recorded here." />

      {entries.length > 0 && (
        <RowList>
          {entries.map((e) => (
            <li key={e.id} className="anim-row flex items-center justify-between gap-4 p-4 text-sm">
              <div className="min-w-0">
                <p className="font-medium break-words">
                  {describeAudit(e)}
                  {e.target && e.action.startsWith("tool.") && <span className="text-muted-foreground font-normal"> ({e.target})</span>}
                </p>
                <time dateTime={e.created_at} className="text-muted-foreground">{new Date(e.created_at).toLocaleString()}</time>
              </div>
              <Status tone={outcomeOf(e).tone}>{outcomeOf(e).text}</Status>
            </li>
          ))}
        </RowList>
      )}

      {loading ? (
        <Loading label="Loading activity" />
      ) : failed ? (
        <ErrorState message="Your activity couldn’t be loaded." onRetry={() => load(entries.at(-1)?.id)} />
      ) : entries.length === 0 ? (
        <EmptyState icon={History} title="Nothing yet">
          {isGuest ? "Sign in to see your activity." : "Actions show up here as they happen."}
        </EmptyState>
      ) : more && (
        <Button variant="outline" onClick={() => load(entries.at(-1)?.id)}>Show older activity</Button>
      )}
    </div>
  )
}
