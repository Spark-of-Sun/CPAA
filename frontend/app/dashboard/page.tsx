"use client"

import { CSSProperties, useEffect, useState } from "react"
import Link from "next/link"
import { Bell, CalendarClock, Check, History, ListTodo, type LucideIcon, Plug, RefreshCw } from "lucide-react"
import { api, AuditEntry, LinkingStatus, Task, Tool } from "@/lib/api"
import { useRemembered } from "@/lib/remember"
import { appLabel } from "@/lib/apps"
import { describeAudit, outcomeOf } from "@/lib/audit"
import { dueMoment, dueText, isOverdue } from "@/lib/task-format"
import { useGreeting } from "@/hooks/use-greeting"
import { useGuest } from "@/contexts/guest-context"
import { EmptyState, ErrorState, Loading, Panel, RowList, Section, Status } from "@/components/dashboard/page"
import { ActivityChart } from "@/components/dashboard/activity-chart"
import { HealthList } from "@/components/health-list"
import { CountUp } from "@/components/reveal"
import { ToolLogo } from "@/components/tool-logo"
import { Button } from "@/components/ui/button"
import { cn } from "@/lib/utils"

const ACTIVITY_LIMIT = 200

type Overview = {
  linking: LinkingStatus | null
  tools: Tool[] | null
  memories: number | null
  gmailAlerts: boolean | null
  tasks: Task[] | null
  activity: AuditEntry[] | null
}

/** null when a part couldn't be loaded, so it is never shown as "none". */
async function read<T>(request: Promise<Response>, pick: (data: any) => T): Promise<T | null> { // eslint-disable-line @typescript-eslint/no-explicit-any
  try {
    const res = await request
    return res.ok ? pick(await res.json()) : null
  } catch {
    return null
  }
}

async function fetchOverview(): Promise<Overview> {
  const [linking, tools, memories, gmailAlerts, tasks, activity] = await Promise.all([
    read<LinkingStatus>(api.getLinkingStatus(), (d) => d),
    read<Tool[]>(api.getConnectedTools(), (d) => (d.tools || []).filter((t: Tool) => t.status === "active")),
    read<number>(api.getMemories(), (d) => d.count || d.memories?.length || 0),
    read<boolean>(api.getTriggerStatus(), (d) => !!d.configured),
    read<Task[]>(api.getTasks("open"), (d) => d.tasks || []),
    read<AuditEntry[]>(api.getAuditLog(undefined, ACTIVITY_LIMIT), (d) => d.entries || []),
  ])
  return { linking, tools, memories, gmailAlerts, tasks, activity }
}

const GUEST: Overview = { linking: { linked: false }, tools: [], memories: 0, gmailAlerts: false, tasks: [], activity: [] }

const isToday = (t: Task) => !!t.due_at && dueMoment(t).toDateString() === new Date().toDateString()

function Stat({ icon: Icon, label, value, href, warn, index }: { icon: LucideIcon; label: string; value: number | null; href: string; warn?: boolean; index: number }) {
  return (
    <li style={{ "--i": index } as CSSProperties} className="anim-pop">
      <Link href={href} className="bg-card group flex h-full flex-col gap-3 rounded-xl border p-4 sm:flex-row sm:items-center sm:gap-4 transition duration-200 hover:-translate-y-0.5 hover:border-primary/50 hover:shadow-lg hover:shadow-black/10">
        <span className={cn("flex size-11 shrink-0 items-center justify-center rounded-lg transition-transform duration-300 group-hover:-rotate-6 group-hover:scale-110",
          warn ? "bg-highlight fill-glow text-highlight-foreground" : "bg-success text-success-foreground")}><Icon aria-hidden="true" className="size-5" /></span>
        <span className="min-w-0">
          {value === null ? <span className="text-muted-foreground block text-sm">Couldn’t check</span> : <CountUp value={value} className="block text-2xl leading-none font-bold tabular-nums" />}
          <span className="text-muted-foreground mt-1.5 block text-sm">{label}</span>
        </span>
      </Link>
    </li>
  )
}

const byDue = (a: Task, b: Task) => (a.due_at ? Date.parse(a.due_at) : Infinity) - (b.due_at ? Date.parse(b.due_at) : Infinity)

export default function DashboardPage() {
  const greeting = useGreeting()
  const { isGuest, user } = useGuest()
  const [data, setData] = useRemembered<Overview | null>("overview", isGuest ? GUEST : null)
  const [refreshing, setRefreshing] = useState(false)

  useEffect(() => {
    if (!isGuest) fetchOverview().then(setData)
  }, [isGuest, setData])

  const load = async () => {
    setRefreshing(true)
    setData(await fetchOverview())
    setRefreshing(false)
  }

  if (!data) return <Loading />

  const { linking, tools, memories, gmailAlerts, tasks, activity } = data
  const steps = [
    { done: linking && linking.linked, title: "Link your WhatsApp number", detail: "This is where you talk to Kai.", href: "/dashboard/whatsapp", action: "Link WhatsApp" },
    { done: tools && tools.length > 0, title: "Connect an integration", detail: "Choose from hundreds. Gmail or Google Calendar is a good start.", href: "/dashboard/integrations", action: "Connect an integration" },
    { done: gmailAlerts, title: "Turn on email alerts", detail: "Choose what is worth interrupting you for.", href: "/dashboard/triggers", action: "Set up alerts" },
  ]
  const unfinished = steps.some((s) => s.done === false)
  const next = steps.findIndex((s) => s.done === false)
  const overdue = tasks?.filter(isOverdue).length ?? 0
  const dueToday = tasks ? tasks.filter((t) => isToday(t) && !isOverdue(t)).length : null
  const headline = isGuest ? "This is where you see everything Kai does for you."
    : overdue ? `${overdue} ${overdue === 1 ? "task is" : "tasks are"} overdue.`
    : dueToday ? `${dueToday} ${dueToday === 1 ? "task is" : "tasks are"} due today.`
    : tasks ? "Nothing is due today." : "What needs doing, and what Kai has been up to."
  const upcoming = tasks && [...tasks].sort(byDue).slice(0, 5)

  return (
    <div className="space-y-10">
      <div className="space-y-4">
        <header className="bg-field relative isolate overflow-hidden rounded-2xl px-6 py-8 text-white sm:px-8">
          <div aria-hidden="true" className="anim-sunrise sun absolute right-10 -bottom-28 -z-10 hidden size-60 sm:block" />
          <h1 className="text-2xl font-bold tracking-tight sm:text-3xl">{isGuest || !user?.name ? greeting : `${greeting}, ${user.name.split(" ")[0]}`}</h1>
          <p className="mt-2 max-w-prose text-lg text-white/90">{headline}</p>
          {!isGuest && (
            <Button size="sm" variant="ghost" onClick={load} disabled={refreshing} className="mt-5 border border-white/40 text-white hover:bg-white/15 hover:text-white">
              <RefreshCw className={cn(refreshing && "animate-spin")} /> Refresh
            </Button>
          )}
        </header>
        <ul className="grid grid-cols-2 gap-3 sm:gap-4 lg:grid-cols-4">
          <Stat index={0} icon={ListTodo} label="Open tasks" value={tasks && tasks.length} href="/dashboard/tasks" />
          <Stat index={1} icon={CalendarClock} label="Due today" value={dueToday} href="/dashboard/tasks" warn={!!dueToday} />
          <Stat index={2} icon={Bell} label="Overdue" value={tasks && overdue} href="/dashboard/tasks" warn={overdue > 0} />
          <Stat index={3} icon={Plug} label="Integrations" value={tools && tools.length} href="/dashboard/integrations" />
        </ul>
      </div>

      {unfinished && (
        <Section title="Finish setting up">
          <ol className="bg-card divide-y rounded-xl border">
            {steps.map((s, i) => (
              <li key={s.title} style={{ "--i": i } as CSSProperties} className="anim-row flex flex-wrap items-center gap-x-4 gap-y-3 p-4 sm:flex-nowrap sm:px-5">
                <span className={cn("flex size-7 shrink-0 items-center justify-center rounded-full text-sm font-semibold",
                  s.done ? "bg-success text-success-foreground" : "border-input border")}>
                  {s.done ? <Check aria-label="Done" className="size-4" /> : i + 1}
                </span>
                <div className="min-w-0 flex-1">
                  <p className={cn("font-semibold", s.done && "text-muted-foreground")}>{s.title}</p>
                  <p className="text-muted-foreground text-sm">{s.done === null ? "Couldn\u2019t check this just now." : s.detail}</p>
                </div>
                {!s.done && (
                  <Button asChild size="sm" variant={i === next ? "default" : "outline"} className="ml-11 sm:ml-0">
                    <Link href={s.href}>{s.action}</Link>
                  </Button>
                )}
              </li>
            ))}
          </ol>
        </Section>
      )}

      <div className="grid grid-cols-1 gap-x-8 gap-y-10 lg:grid-cols-[minmax(0,3fr)_minmax(0,2fr)]">
        <div className="space-y-10">
          <Section title="Open tasks" actions={<Button asChild variant="link" className="h-auto p-0"><Link href="/dashboard/tasks">See all tasks</Link></Button>}>
            {!upcoming ? (
              <ErrorState message="Your tasks couldn’t be loaded." onRetry={load} />
            ) : upcoming.length === 0 ? (
              <EmptyState icon={ListTodo} title="Nothing to do">Tell Kai “remind me to…” on WhatsApp, or add a task yourself.</EmptyState>
            ) : (
              <RowList>
                {upcoming.map((t, i) => (
                  <li key={t.id} style={{ "--i": i } as CSSProperties} className="anim-row flex items-start justify-between gap-4 px-4 py-3 text-sm">
                    <span className="min-w-0 font-medium break-words">{t.title}</span>
                    {t.due_at && (isOverdue(t)
                      ? <Status tone="danger">Overdue</Status>
                      : <span className="text-muted-foreground shrink-0">{dueText(t)}</span>)}
                  </li>
                ))}
              </RowList>
            )}
          </Section>

          <Section title="Recent activity" actions={<Button asChild variant="link" className="h-auto p-0"><Link href="/dashboard/activity">See all activity</Link></Button>}>
            {!activity ? (
              <ErrorState message="Your activity couldn’t be loaded." onRetry={load} />
            ) : activity.length === 0 ? (
              <EmptyState icon={History} title="Nothing yet">Everything Kai does for you is listed here.</EmptyState>
            ) : (
              <RowList>
                {activity.slice(0, 5).map((e, i) => (
                  <li key={e.id} style={{ "--i": i } as CSSProperties} className="anim-row flex items-center justify-between gap-4 px-4 py-3 text-sm">
                    <span className="min-w-0 break-words">{describeAudit(e)}</span>
                    <Status tone={outcomeOf(e).tone}>{outcomeOf(e).text}</Status>
                  </li>
                ))}
              </RowList>
            )}
          </Section>
        </div>

        <div className="space-y-10">
          {activity && activity.length > 0 && <Section title="Kai this week"><ActivityChart entries={activity} limit={ACTIVITY_LIMIT} /></Section>}
          <Section title="Connections">
            <Panel className="p-0 text-sm">
              <dl className="divide-y">
                <div className="flex items-center justify-between gap-4 px-4 py-3">
                  <dt className="text-muted-foreground">WhatsApp</dt>
                  <dd className="font-medium">{!linking ? "Couldn’t check" : linking.linked ? linking.phone_number : "Not linked"}</dd>
                </div>
                <div className="flex items-center justify-between gap-4 px-4 py-3">
                  <dt className="text-muted-foreground">Integrations</dt>
                  <dd className="flex flex-wrap justify-end gap-2 font-medium">
                    {!tools ? "Couldn’t check" : tools.length === 0 ? "None yet" : tools.map((t) => <ToolLogo key={t.toolkit} name={t.toolkit} alt={appLabel(t.toolkit)} size="sm" />)}
                  </dd>
                </div>
                <div className="flex items-center justify-between gap-4 px-4 py-3">
                  <dt className="text-muted-foreground">Email alerts</dt>
                  <dd className="font-medium">{gmailAlerts === null ? "Couldn’t check" : gmailAlerts ? "On" : "Off"}</dd>
                </div>
                <div className="flex items-center justify-between gap-4 px-4 py-3">
                  <dt className="text-muted-foreground">Memories</dt>
                  <dd className="font-medium">{memories ?? "Couldn’t check"}</dd>
                </div>
              </dl>
            </Panel>
          </Section>
          <Section title="Service status">
            <Panel className="px-4 py-1"><HealthList /></Panel>
          </Section>
        </div>
      </div>
    </div>
  )
}
