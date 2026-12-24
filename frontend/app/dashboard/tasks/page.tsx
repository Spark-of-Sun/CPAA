"use client"

import { CSSProperties, FormEvent, useCallback, useEffect, useRef, useState } from "react"
import { api, Task, TaskPriority, TaskStatus } from "@/lib/api"
import { recall, remember } from "@/lib/remember"
import { appLabel } from "@/lib/apps"
import { errorText, NETWORK_ERROR } from "@/lib/errors"
import { dueText, isOverdue, PRIORITY_TONE } from "@/lib/task-format"
import { useGuest } from "@/contexts/guest-context"
import { EmptyState, ErrorState, Loading, PageHeader, Panel, RowList, Segmented, Status } from "@/components/dashboard/page"
import { Button } from "@/components/ui/button"
import { Checkbox } from "@/components/ui/checkbox"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { NativeSelect } from "@/components/ui/native-select"
import { cn } from "@/lib/utils"
import { toast } from "sonner"
import { ExternalLink, ListTodo, Loader2, Trash2 } from "lucide-react"

const PRIORITIES: { value: TaskPriority; label: string }[] = [
  { value: "low", label: "Low" }, { value: "medium", label: "Medium" }, { value: "high", label: "High" },
]
const VIEWS: { value: TaskStatus; label: string }[] = [
  { value: "open", label: "Open" }, { value: "done", label: "Done" }, { value: "dismissed", label: "Dismissed" },
]

export default function TasksPage() {
  const { isGuest, requireAuth } = useGuest()
  const [view, setView] = useState<TaskStatus>("open")
  const [tasks, setTasks] = useState<Task[]>(() => recall("tasks:open") ?? [])
  const [loading, setLoading] = useState(() => !recall("tasks:open"))
  const [failed, setFailed] = useState(false)
  const [finishing, setFinishing] = useState<string | null>(null)
  const [adding, setAdding] = useState(false)
  const [title, setTitle] = useState("")
  const [day, setDay] = useState("")
  const [time, setTime] = useState("")
  const [priority, setPriority] = useState<TaskPriority>("medium")

  const current = useRef(view) // the tab on screen now, for replies that arrive after switching

  const load = useCallback(async () => {
    const asked = current.current
    try {
      const res = await api.getTasks(asked)
      const next: Task[] | null = res.ok ? (await res.json()).tasks : null
      if (next) remember(`tasks:${asked}`, next)
      if (asked !== current.current) return
      setFailed(!next)
      if (next) setTasks(next)
    } catch {
      if (asked === current.current) setFailed(true)
    } finally {
      if (asked === current.current) setLoading(false)
    }
  }, [])

  useEffect(() => {
    current.current = view
    if (isGuest) setLoading(false)
    else load()
  }, [isGuest, load, view])

  const add = async (e: FormEvent) => {
    e.preventDefault()
    if (!requireAuth(undefined, { title: "Sign in to add tasks", action: "save tasks and reminders" })) return
    setAdding(true)
    try {
      const res = await api.createTask({ title, priority, due: day ? (time ? new Date(`${day}T${time}`).toISOString() : day) : undefined })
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
      toast.error(NETWORK_ERROR)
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
      toast.error(NETWORK_ERROR)
    }
    await load()
  }

  const toggle = async (t: Task, done: boolean) => {
    if (!done) return run(api.updateTask(t.id, { status: "open" }), "Task reopened")
    setFinishing(t.id)
    // Let the row cross itself out and slide away before the list reloads
    const seen = new Promise((r) => setTimeout(r, 950))
    const request = api.updateTask(t.id, { status: "done" })
    await Promise.allSettled([request, seen])
    await run(request, "Task done")
    setFinishing(null)
  }

  return (
    <div className="max-w-4xl space-y-8">
      <PageHeader title="Tasks" description="Added by you, saved in chat, or found in your emails and messages. Reminders arrive on WhatsApp." />

      <Panel>
        <form onSubmit={add} className="space-y-4">
          <div className="space-y-1.5">
            <Label htmlFor="task-title">New task</Label>
            <Input id="task-title" placeholder="What needs to be done?" value={title} maxLength={300} onChange={(e) => setTitle(e.target.value)} />
          </div>
          <div className="grid gap-4 sm:grid-cols-[1fr_1fr_1fr_auto] sm:items-end">
            <div className="space-y-1.5">
              <Label htmlFor="task-day">Due date</Label>
              <Input id="task-day" type="date" value={day} onChange={(e) => setDay(e.target.value)} />
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="task-time">Time (optional)</Label>
              <Input id="task-time" type="time" value={time} disabled={!day} onChange={(e) => setTime(e.target.value)} />
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="task-priority">Priority</Label>
              <NativeSelect id="task-priority" className="block" value={priority} onChange={(e) => setPriority(e.target.value as TaskPriority)}>
                {PRIORITIES.map((p) => <option key={p.value} value={p.value}>{p.label}</option>)}
              </NativeSelect>
            </div>
            <Button type="submit" disabled={adding || !title.trim()}>
              {adding && <Loader2 className="animate-spin" />} Add task
            </Button>
          </div>
        </form>
      </Panel>

      <div className="space-y-4">
        <Segmented label="Show tasks" value={view} options={VIEWS}
          onChange={(s) => { if (s !== view) { const had = recall<Task[]>(`tasks:${s}`); setLoading(!isGuest && !had); setTasks(had ?? []); setView(s) } }} />

        {loading ? (
          <Loading label="Loading tasks" />
        ) : failed ? (
          <ErrorState message="Your tasks couldn’t be loaded." onRetry={load} />
        ) : tasks.length === 0 ? (
          <EmptyState icon={ListTodo} title={view === "open" ? "Nothing to do" : `No ${view} tasks`}>
            {view === "open" && "Add a task above, or tell Kai “remind me to…” on WhatsApp."}
          </EmptyState>
        ) : (
          <RowList>
            {tasks.map((t, i) => (
              <li key={t.id} style={{ "--i": Math.min(i, 12) } as CSSProperties} className={cn("flex items-start gap-3 p-4", finishing === t.id ? "task-finishing" : "anim-row")}>
                <Checkbox className="mt-0.5" checked={t.status === "done" || finishing === t.id} disabled={finishing === t.id}
                  aria-label={t.status === "done" ? `Reopen ${t.title}` : `Mark ${t.title} as done`}
                  onCheckedChange={(c) => toggle(t, !!c)} />
                <div className="min-w-0 flex-1 space-y-1">
                  <p className="text-[0.9375rem] font-medium break-words"><span className={cn("task-title", t.status !== "open" && "text-muted-foreground line-through")}>{t.title}</span></p>
                  {t.details && <p className="text-muted-foreground text-sm break-words">{t.details}</p>}
                  <div className="text-muted-foreground flex flex-wrap items-center gap-x-3 gap-y-1 text-sm">
                    {t.priority !== "medium" && <Status tone={PRIORITY_TONE[t.priority]}>{t.priority === "high" ? "High priority" : "Low priority"}</Status>}
                    {t.due_at && (isOverdue(t)
                      ? <span className="text-danger-foreground font-semibold">Overdue, was due {dueText(t)}</span>
                      : <span>Due {dueText(t)}</span>)}
                    {t.assignee && <span>For {t.assignee}</span>}
                    {t.source_url?.startsWith("https://") ? (
                      <a href={t.source_url} target="_blank" rel="noreferrer" className="hover:text-foreground inline-flex items-center gap-1 underline underline-offset-2">
                        From {appLabel(t.source)} <ExternalLink aria-hidden="true" className="size-3.5" />
                      </a>
                    ) : !["chat", "dashboard"].includes(t.source) && <span>From {appLabel(t.source)}</span>}
                  </div>
                </div>
                {t.status === "open" ? (
                  <Button size="sm" variant="ghost" aria-label={`Dismiss ${t.title}`} onClick={() => run(api.updateTask(t.id, { status: "dismissed" }), "Task dismissed")}>Dismiss</Button>
                ) : (
                  <Button size="icon-sm" variant="ghost" aria-label={`Delete ${t.title}`} onClick={() => run(api.deleteTask(t.id), "Task deleted")}><Trash2 /></Button>
                )}
              </li>
            ))}
          </RowList>
        )}
      </div>
    </div>
  )
}
