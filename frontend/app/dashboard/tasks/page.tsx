"use client"

import { FormEvent, useCallback, useEffect, useState } from "react"
import { api, Task, TaskPriority, TaskStatus } from "@/lib/api"
import { useGuest } from "@/contexts/guest-context"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Badge } from "@/components/ui/badge"
import { Checkbox } from "@/components/ui/checkbox"
import { toast } from "sonner"
import { ExternalLink, ListTodo, Loader2, Plus, Trash2 } from "lucide-react"

const PRIORITIES: TaskPriority[] = ["low", "medium", "high"]
const PRIORITY_STYLE: Record<TaskPriority, string> = {
  low: "bg-emerald-500/10 text-emerald-700 dark:text-emerald-400",
  medium: "bg-amber-500/10 text-amber-700 dark:text-amber-400",
  high: "bg-red-500/10 text-red-700 dark:text-red-400",
}
const SELECT = "h-9 rounded-md border border-input bg-background px-3 text-sm"

async function errorText(res: Response) {
  try {
    const d = await res.json()
    return typeof d.detail === "string" ? d.detail : "Something went wrong"
  } catch {
    return `Request failed (${res.status})`
  }
}

function dueText(t: Task) {
  if (!t.due_at) return null
  return new Date(t.due_at).toLocaleString(undefined, t.due_has_time
    ? { weekday: "short", day: "numeric", month: "short", hour: "numeric", minute: "2-digit" }
    : { weekday: "short", day: "numeric", month: "short" })
}

export default function TasksPage() {
  const { isGuest, requireAuth } = useGuest()
  const [view, setView] = useState<TaskStatus>("open")
  const [tasks, setTasks] = useState<Task[]>([])
  const [loading, setLoading] = useState(true)
  const [failed, setFailed] = useState(false)
  const [adding, setAdding] = useState(false)
  const [title, setTitle] = useState("")
  const [day, setDay] = useState("")
  const [time, setTime] = useState("")
  const [priority, setPriority] = useState<TaskPriority>("medium")

  const load = useCallback(async () => {
    try {
      const res = await api.getTasks(view)
      setFailed(!res.ok)
      if (res.ok) setTasks((await res.json()).tasks)
    } catch {
      setFailed(true)
    } finally {
      setLoading(false)
    }
  }, [view])

  useEffect(() => {
    if (isGuest) setLoading(false)
    else load()
  }, [isGuest, load])

  const add = async (e: FormEvent) => {
    e.preventDefault()
    if (!requireAuth(undefined, { title: "Sign In to Add Tasks", action: "save tasks and reminders" })) return
    setAdding(true)
    try {
      const res = await api.createTask({ title, priority, due: day ? (time ? `${day}T${time}` : day) : undefined })
      if (!res.ok) {
        toast.error(await errorText(res))
        return
      }
      setTitle("")
      setDay("")
      setTime("")
      setPriority("medium")
      toast.success("Task added")
      if (view === "open") load()
      else setView("open")
    } catch {
      toast.error("Network error. Please try again.")
    } finally {
      setAdding(false)
    }
  }

  const run = async (request: Promise<Response>, done: string) => {
    try {
      const res = await request
      if (res.ok) toast.success(done)
      else toast.error(await errorText(res))
    } catch {
      toast.error("Network error. Please try again.")
    }
    load()
  }

  return (
    <div className="max-w-3xl space-y-6">
      <div>
        <h1 className="text-3xl font-extrabold tracking-tight">Tasks</h1>
        <p className="text-muted-foreground mt-1 text-sm">
          Added by you, saved in chat, or found in your emails and messages. Reminders arrive on WhatsApp.
        </p>
      </div>

      <form onSubmit={add} className="rounded-2xl border border-border/70 bg-card/40 p-4 flex flex-wrap gap-2">
        <Input aria-label="Task" placeholder="What needs to be done?" value={title} maxLength={300}
          onChange={(e) => setTitle(e.target.value)} className="basis-full" />
        <Input aria-label="Due date" type="date" value={day} onChange={(e) => setDay(e.target.value)} className="w-auto" />
        <Input aria-label="Due time (optional)" type="time" value={time} disabled={!day}
          onChange={(e) => setTime(e.target.value)} className="w-auto" />
        <select aria-label="Priority" value={priority} className={SELECT}
          onChange={(e) => setPriority(e.target.value as TaskPriority)}>
          {PRIORITIES.map((p) => <option key={p} value={p}>{p[0].toUpperCase() + p.slice(1)} priority</option>)}
        </select>
        <Button type="submit" disabled={adding || !title.trim()} className="ml-auto">
          {adding ? <Loader2 className="size-4 animate-spin" /> : <Plus className="size-4" />} Add task
        </Button>
      </form>

      <div className="flex gap-1">
        {(["open", "done", "dismissed"] as TaskStatus[]).map((s) => (
          <Button key={s} size="sm" variant={view === s ? "secondary" : "ghost"} aria-pressed={view === s}
            onClick={() => { if (s !== view) { setLoading(!isGuest); setTasks([]); setView(s) } }}>
            {s[0].toUpperCase() + s.slice(1)}
          </Button>
        ))}
      </div>

      {loading ? (
        <div className="flex h-40 items-center justify-center"><Loader2 className="size-6 animate-spin text-muted-foreground" /></div>
      ) : failed ? (
        <div className="rounded-2xl border border-border p-8 text-center text-sm text-muted-foreground space-y-3">
          <p>Your tasks couldn&apos;t be loaded.</p>
          <Button variant="outline" size="sm" onClick={load}>Try again</Button>
        </div>
      ) : tasks.length === 0 ? (
        <div className="rounded-2xl border border-dashed border-border p-10 text-center text-sm text-muted-foreground">
          <ListTodo className="size-6 mx-auto mb-2" />
          {view === "open" ? "Nothing to do. Add a task above, or tell Kai “remind me to…” on WhatsApp." : `No ${view} tasks.`}
        </div>
      ) : (
        <ul className="rounded-2xl border border-border/70 bg-card/40 divide-y divide-border/60">
          {tasks.map((t) => {
            const overdue = t.status === "open" && !!t.due_at && new Date(t.due_at) < new Date()
            return (
              <li key={t.id} className="flex items-start gap-3 p-4">
                <Checkbox className="mt-0.5" checked={t.status === "done"}
                  aria-label={t.status === "done" ? `Reopen ${t.title}` : `Mark ${t.title} as done`}
                  onCheckedChange={(c) => run(api.updateTask(t.id, { status: c ? "done" : "open" }), c ? "Done" : "Reopened")} />
                <div className="min-w-0 flex-1 space-y-1">
                  <p className={`text-sm font-medium break-words ${t.status === "open" ? "" : "text-muted-foreground line-through"}`}>{t.title}</p>
                  {t.details && <p className="text-xs text-muted-foreground break-words">{t.details}</p>}
                  <div className="flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
                    <Badge variant="secondary" className={PRIORITY_STYLE[t.priority]}>{t.priority}</Badge>
                    {t.due_at && (
                      <span className={overdue ? "text-red-600 dark:text-red-400 font-medium" : ""}>
                        {overdue ? "Overdue: " : "Due "}{dueText(t)}
                      </span>
                    )}
                    {t.assignee && <span>For {t.assignee}</span>}
                    {t.source_url?.startsWith("https://") ? (
                      <a href={t.source_url} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 underline underline-offset-2">
                        From {t.source} <ExternalLink className="size-3" />
                      </a>
                    ) : !["chat", "dashboard"].includes(t.source) && <span>From {t.source}</span>}
                  </div>
                </div>
                {t.status === "open" && (
                  <Button size="sm" variant="ghost" onClick={() => run(api.updateTask(t.id, { status: "dismissed" }), "Dismissed")}>Dismiss</Button>
                )}
                {t.status !== "open" && (
                  <Button size="icon" variant="ghost" aria-label={`Delete ${t.title}`} onClick={() => run(api.deleteTask(t.id), "Deleted")}>
                    <Trash2 className="size-4" />
                  </Button>
                )}
              </li>
            )
          })}
        </ul>
      )}
    </div>
  )
}
