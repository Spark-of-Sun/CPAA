"use client"

import { useCallback, useEffect, useMemo, useRef, useState } from "react"
import Link from "next/link"
import { api, TriggerChoice, TriggerException, TriggerItem, TriggerSettings } from "@/lib/api"
import { useRemembered } from "@/lib/remember"
import { appLabel } from "@/lib/apps"
import { errorText, NETWORK_ERROR } from "@/lib/errors"
import { useGuest } from "@/contexts/guest-context"
import { EmptyState, ErrorState, Loading, Notice, PageHeader, Panel, RowList, Section, Segmented, Status, type Tone } from "@/components/dashboard/page"
import { Button } from "@/components/ui/button"
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { Switch } from "@/components/ui/switch"
import { Textarea } from "@/components/ui/textarea"
import { toast } from "sonner"
import { Bell, Inbox, Loader2, Plus, Trash2 } from "lucide-react"

const CHOICES: { value: TriggerChoice; label: string }[] = [
  { value: "ignore", label: "Ignore" }, { value: "low", label: "Low" }, { value: "medium", label: "Medium" }, { value: "high", label: "High" },
]
const PRIORITY: Record<string, { text: string; tone: Tone }> = {
  high: { text: "High", tone: "strong" },
  medium: { text: "Medium", tone: "attention" },
  low: { text: "Low", tone: "info" },
  insignificant: { text: "Ignored", tone: "neutral" },
}
/** What each priority means for the person, in their terms. */
const RULES = [
  { name: "High", tone: "strong" as Tone, text: "Sent to you on WhatsApp right away" },
  { name: "Medium", tone: "attention" as Tone, text: "Mentioned next time you chat" },
  { name: "Low", tone: "info" as Tone, text: "Saved for the daily summary" },
]

type Question = { id: string; text: string }
type SettingsResponse = {
  tier: "free" | "pro"
  settings: TriggerSettings
  /** Only those that offer alerts */
  connected_toolkits: string[]
  any_connected?: boolean
  mode: string
}
const switchedOn = (d: SettingsResponse) => Object.entries(d.settings.toolkits || {}).filter(([, t]) => t.enabled).map(([name]) => name)

type Activity = {
  recent: TriggerItem[]
  pending_medium: TriggerItem[]
  pending_summary: TriggerItem[]
  held_messages: number
  window_open: boolean
}

export default function AlertsPage() {
  const { isGuest, requireAuth } = useGuest()
  const [data, setData] = useRemembered<SettingsResponse | null>("alerts", null)
  const loaded = useRef(data?.settings) // as last sent by the server, to tell what was edited here
  const [questions, setQuestions] = useRemembered<Question[]>("alerts:questions", [])
  const [defaults, setDefaults] = useRemembered<Record<string, TriggerChoice>>("alerts:defaults", {}) // starting importance for some apps
  const [activity, setActivity] = useRemembered<Activity | null>("alerts:activity", null)
  const [loading, setLoading] = useState(!data)
  const [busyToolkit, setBusyToolkit] = useState<string | null>(null)
  const [saving, setSaving] = useState(false)
  const [failed, setFailed] = useState(false)

  // survey dialog
  const [surveyOpen, setSurveyOpen] = useState(false)
  const [surveyFor, setSurveyFor] = useState<string | null>(null) // toolkit to enable after the survey
  const [answers, setAnswers] = useState<Record<string, TriggerChoice>>({})
  const [toolkitAnswers, setToolkitAnswers] = useState<Record<string, TriggerChoice>>({})

  // editable copy of settings
  const [draft, setDraft] = useState<TriggerSettings | null>(data?.settings ?? null)
  const [channels, setChannels] = useState<string | null>(data?.settings.slack_channels.join(", ") ?? null) // as typed; split when saving

  const load = useCallback(async () => {
    try {
      const [s, q, a] = await Promise.all([api.getTriggerSettings(), api.getTriggerSurvey(), api.getTriggerActivity()])
      if (s.ok) {
        const d: SettingsResponse = await s.json()
        setData(d)
        // Take over what changed on the server, but keep what is being edited here
        const before = loaded.current
        loaded.current = d.settings
        setDraft((old) => (!old || !before ? d.settings : Object.fromEntries(Object.entries({ ...d.settings, ...old }).map(([k, mine]) => {
          const key = k as keyof TriggerSettings
          return [k, JSON.stringify(mine) === JSON.stringify(before[key]) ? d.settings[key] : mine]
        })) as unknown as TriggerSettings))
        const typed = d.settings.slack_channels.join(", ")
        setChannels((old) => (old === null || old === before?.slack_channels.join(", ") ? typed : old))
      }
      setFailed(!s.ok || !q.ok)
      if (q.ok) {
        const survey = await q.json()
        setQuestions(survey.questions || [])
        setDefaults(survey.toolkit_defaults || {})
      }
      if (a.ok) setActivity(await a.json())
    } catch {
      setFailed(true)
    } finally {
      setLoading(false)
    }
  }, [setData, setQuestions, setDefaults, setActivity])

  useEffect(() => {
    if (!isGuest) load()
    else setLoading(false)
  }, [isGuest, load])

  // New items and ratings arrive while the page is open
  useEffect(() => {
    if (isGuest) return
    const refresh = async () => {
      if (document.hidden) return
      const res = await api.getTriggerActivity().catch(() => null)
      if (res?.ok) setActivity(await res.json())
    }
    const timer = setInterval(refresh, 10_000)
    document.addEventListener("visibilitychange", refresh)
    return () => { clearInterval(timer); document.removeEventListener("visibilitychange", refresh) }
  }, [isGuest, setActivity])

  const isPro = data?.tier === "pro"
  const surveyDone = useMemo(
    () => !!data && questions.length > 0 && questions.every((q) => data.settings.survey.answers?.[q.id]),
    [data, questions],
  )

  const openSurvey = (toolkit: string | null) => {
    if (!data) return
    setAnswers({ ...(data.settings.survey.answers || {}) })
    const shown = [...data.connected_toolkits, ...switchedOn(data), ...(toolkit ? [toolkit] : [])]
    const preset = Object.fromEntries(shown.filter((t) => defaults[t]).map((t) => [t, defaults[t]]))
    setToolkitAnswers({ ...preset, ...(data.settings.survey.toolkits || {}) })
    setSurveyFor(toolkit)
    setSurveyOpen(true)
  }

  const enable = async (toolkit: string, toolkitAnswer?: string) => {
    setBusyToolkit(toolkit)
    try {
      const res = await api.enableTriggers(toolkit, toolkitAnswer)
      if (!res.ok) {
        toast.error(await errorText(res))
        return
      }
      toast.success(`${appLabel(toolkit)} alerts are on`)
      await load()
    } catch {
      toast.error(NETWORK_ERROR)
    } finally {
      setBusyToolkit(null)
    }
  }

  const toggle = async (toolkit: string, on: boolean) => {
    if (isGuest) {
      requireAuth(undefined, { title: "Sign in to use alerts", action: "turn on alerts for your integrations" })
      return
    }
    if (!data) return
    if (!on) {
      setBusyToolkit(toolkit)
      try {
        const res = await api.disableTriggers(toolkit)
        if (!res.ok) toast.error(await errorText(res))
        else toast.success(`${appLabel(toolkit)} alerts are off`)
        await load()
      } catch {
        toast.error(NETWORK_ERROR)
      } finally {
        setBusyToolkit(null)
      }
      return
    }
    // survey must be complete (general questions + this toolkit) before turning on
    if (!surveyDone || !(data.settings.survey.toolkits?.[toolkit] || defaults[toolkit])) {
      openSurvey(toolkit)
      return
    }
    await enable(toolkit)
  }

  const submitSurvey = async () => {
    const missing = questions.filter((q) => !answers[q.id])
    if (missing.length) {
      toast.error(`Answer all ${questions.length} questions (${missing.length} left)`)
      return
    }
    if (surveyFor && !toolkitAnswers[surveyFor]) {
      toast.error(`Choose how important ${appLabel(surveyFor)} is`)
      return
    }
    setSaving(true)
    try {
      const res = await api.submitTriggerSurvey(answers, toolkitAnswers)
      if (!res.ok) {
        toast.error(await errorText(res))
        return
      }
      setSurveyOpen(false)
      if (surveyFor) await enable(surveyFor, toolkitAnswers[surveyFor])
      else {
        toast.success("Priorities saved")
        await load()
      }
    } catch {
      toast.error(NETWORK_ERROR)
    } finally {
      setSaving(false)
    }
  }

  const save = async (patch: Partial<TriggerSettings>) => {
    setSaving(true)
    try {
      const res = await api.updateTriggerSettings(patch)
      if (!res.ok) {
        toast.error(await errorText(res))
        return
      }
      toast.success("Saved")
      const { settings } = await res.json()
      setDraft((old) => old && { ...old, ...Object.fromEntries(Object.keys(patch).map((k) => [k, settings[k]])) })
      await load()
    } catch {
      toast.error(NETWORK_ERROR)
    } finally {
      setSaving(false)
    }
  }

  const setExc = (kind: "emails" | "phrases", list: TriggerException[]) =>
    draft && setDraft({ ...draft, exceptions: { ...draft.exceptions, [kind]: list } })

  const header = (
    <PageHeader
      title="Alerts"
      description="Kai rates new activity in your integrations and decides what is worth interrupting you for."
      actions={data && !isGuest && <Button variant="outline" size="sm" onClick={() => openSurvey(null)}>{surveyDone ? "Change priorities" : "Set priorities"}</Button>}
    />
  )
  const rules = (
    <dl className="bg-card grid divide-y rounded-xl border sm:grid-cols-3 sm:divide-x sm:divide-y-0">
      {RULES.map((rule) => (
        <div key={rule.name} className="flex items-center gap-3 p-4 sm:block sm:p-5">
          <dt><Status tone={rule.tone}>{rule.name}</Status></dt>
          <dd className="text-sm sm:mt-2.5">{rule.text}</dd>
        </div>
      ))}
    </dl>
  )

  if (loading) return <Loading label="Loading alerts" />

  if (isGuest) {
    return (
      <div className="max-w-4xl space-y-8">
        {header}
        {rules}
        <EmptyState icon={Bell} title="Alerts work with your own integrations"
          action={<Button size="sm" onClick={() => requireAuth(undefined, { title: "Sign in to use alerts", action: "turn on alerts for your integrations" })}>Sign in</Button>}>
          Sign in and connect an integration to choose what reaches you on WhatsApp.
        </EmptyState>
      </div>
    )
  }

  if (!data || !draft) {
    return (
      <div className="max-w-4xl space-y-8">
        {header}
        <ErrorState message="Your alert settings couldn’t be loaded." onRetry={() => { setLoading(true); load() }} />
      </div>
    )
  }

  const toolkits = Array.from(new Set([...data.connected_toolkits, ...switchedOn(data)])).sort()
  const items = activity
    ? [...activity.pending_medium, ...activity.pending_summary, ...activity.recent]
      .filter((it, i, arr) => arr.findIndex((x) => x.id === it.id) === i)
      .sort((a, b) => b.ts - a.ts)
      .slice(0, 30)
    : []
  const numberField = (id: string, text: string, value: number, onChange: (n: number) => void) => (
    <div className="flex-1 space-y-1.5">
      <Label htmlFor={id}>{text}</Label>
      <Input id={id} type="number" min={0} value={value} onChange={(e) => onChange(Number(e.target.value))} />
    </div>
  )

  return (
    <div className="max-w-4xl space-y-12">
      {header}
      {failed && <ErrorState message="Some of your alert settings couldn’t be refreshed." onRetry={load} />}
      {activity && activity.held_messages > 0 && (
        <Notice title={`${activity.held_messages} ${activity.held_messages === 1 ? "alert is" : "alerts are"} waiting`}>
          Send Kai any message on WhatsApp to receive {activity.held_messages === 1 ? "it" : "them"}.
        </Notice>
      )}
      {activity && !activity.held_messages && !activity.window_open && data.mode === "production" && (
        <Notice title="WhatsApp alerts are paused">Send Kai any message on WhatsApp to start them again.</Notice>
      )}

      {rules}

      <Section title="Integrations" description="Your connected integrations that can send alerts.">
        {toolkits.length === 0 ? (
          <EmptyState icon={Bell} title={data.any_connected ? "None of your integrations can send alerts" : "No integrations connected"} action={<Button asChild size="sm"><Link href="/dashboard/integrations">Connect an integration</Link></Button>}>
            Alerts start with a connected integration, such as Gmail.
          </EmptyState>
        ) : (
          <RowList>
            {toolkits.map((t) => {
              const on = !!data.settings.toolkits?.[t]?.enabled
              const importance = data.settings.survey.toolkits?.[t] || defaults[t]
              return (
                <li key={t} className="flex items-center justify-between gap-4 p-4">
                  <div>
                    <p className="font-semibold">{appLabel(t)}</p>
                    <p className="text-muted-foreground text-sm">
                      {on ? "Alerts are on" : "Alerts are off"}{importance && `, ${importance === "ignore" ? "ignored" : `${importance} importance`}`}
                    </p>
                  </div>
                  {busyToolkit === t
                    ? <Loader2 aria-label="Saving" className="size-4 animate-spin" />
                    : <Switch aria-label={`${appLabel(t)} alerts`} checked={on} onCheckedChange={(v) => toggle(t, v)} />}
                </li>
              )
            })}
          </RowList>
        )}
      </Section>

      <Section title="Exceptions" description="These always get the priority you choose, whatever the rating says.">
        <Panel className="space-y-7">
          {(["emails", "phrases"] as const).map((kind) => (
            <fieldset key={kind} className="min-w-0 space-y-3">
              <legend className="mb-3 text-sm font-semibold">{kind === "emails" ? "Senders" : "Phrases"}</legend>
              {draft.exceptions[kind].map((e, i) => {
                const update = (patch: Partial<TriggerException>) => {
                  const list = [...draft.exceptions[kind]]
                  list[i] = { ...e, ...patch }
                  setExc(kind, list)
                }
                return (
                  <div key={i} className="flex flex-wrap items-center gap-2">
                    <Input className="min-w-48 flex-1" value={e.value} aria-label={kind === "emails" ? "Sender’s email or name" : "Phrase"}
                      placeholder={kind === "emails" ? "boss@company.com" : "invoice overdue"} onChange={(ev) => update({ value: ev.target.value })} />
                    <Segmented label="Priority" value={e.priority} options={CHOICES} onChange={(c) => update({ priority: c })} />
                    <Button variant="ghost" size="icon-sm" aria-label={`Remove ${e.value || "this exception"}`}
                      onClick={() => setExc(kind, draft.exceptions[kind].filter((_, j) => j !== i))}><Trash2 /></Button>
                  </div>
                )
              })}
              <Button variant="outline" size="sm" onClick={() => setExc(kind, [...draft.exceptions[kind], { value: "", priority: "high" }])}>
                <Plus /> {kind === "emails" ? "Add sender" : "Add phrase"}
              </Button>
            </fieldset>
          ))}
          <div className="space-y-1.5">
            <Label htmlFor="rules">Anything else Kai should know</Label>
            <Textarea id="rules" value={draft.rules_text} maxLength={1000} placeholder="Anything about the Acme launch is high priority this month."
              onChange={(e) => setDraft({ ...draft, rules_text: e.target.value })} />
          </div>
          <Button disabled={saving} onClick={() => save({ exceptions: draft.exceptions, rules_text: draft.rules_text })}>Save exceptions</Button>
        </Panel>
      </Section>

      <Section title="Schedule">
        <Panel className="space-y-7">
          <div className="grid gap-4 sm:grid-cols-2">
            <div className="space-y-1.5">
              <Label htmlFor="summary-time">Daily summary at</Label>
              <Input id="summary-time" type="time" value={draft.summary_time} onChange={(e) => setDraft({ ...draft, summary_time: e.target.value })} />
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="timezone">Time zone</Label>
              <Input id="timezone" value={draft.timezone} onChange={(e) => setDraft({ ...draft, timezone: e.target.value })} />
            </div>
          </div>
          <fieldset className="space-y-3">
            <legend className="text-sm font-semibold">Quiet hours</legend>
            <p className="text-muted-foreground text-sm">Urgent alerts still come through.</p>
            {draft.quiet_hours.map((w, i) => {
              const update = (patch: Partial<typeof w>) => {
                const q = [...draft.quiet_hours]
                q[i] = { ...w, ...patch }
                setDraft({ ...draft, quiet_hours: q })
              }
              return (
                <div key={i} className="flex items-center gap-2">
                  <Input type="time" aria-label="Quiet from" className="w-32 px-2" value={w.start} onChange={(e) => update({ start: e.target.value })} />
                  <span className="text-muted-foreground text-sm">to</span>
                  <Input type="time" aria-label="Quiet until" className="w-32 px-2" value={w.end} onChange={(e) => update({ end: e.target.value })} />
                  <Button variant="ghost" size="icon-sm" aria-label="Remove these quiet hours"
                    onClick={() => setDraft({ ...draft, quiet_hours: draft.quiet_hours.filter((_, j) => j !== i) })}><Trash2 /></Button>
                </div>
              )
            })}
            <Button variant="outline" size="sm" onClick={() => setDraft({ ...draft, quiet_hours: [...draft.quiet_hours, { start: "22:00", end: "07:00" }] })}>
              <Plus /> Add quiet hours
            </Button>
          </fieldset>
          <Button disabled={saving} onClick={() => save({ summary_time: draft.summary_time, timezone: draft.timezone, quiet_hours: draft.quiet_hours })}>Save schedule</Button>
        </Panel>
      </Section>

      <Section title="Storage and timing"
        description="How long items are kept, and how often new ones are rated. Your chosen senders and phrases skip the wait."
        actions={!isPro && <Status>Pro plan only</Status>}>
        <Panel>
          <fieldset disabled={!isPro} className="min-w-0 space-y-7 disabled:opacity-60">
            {(["item", "chat"] as const).map((k) => (
              <div key={k} className="space-y-3">
                <p className="text-sm font-semibold">{k === "item" ? "Email, issues and files" : "Chat messages"}</p>
                <div className="flex items-end gap-4">
                  {numberField(`${k}-count`, "Keep the newest", draft.storage[k].count, (n) => setDraft({ ...draft, storage: { ...draft.storage, [k]: { ...draft.storage[k], count: n } } }))}
                  {numberField(`${k}-minutes`, "Or from the last (minutes)", draft.storage[k].minutes, (n) => setDraft({ ...draft, storage: { ...draft.storage, [k]: { ...draft.storage[k], minutes: n } } }))}
                </div>
              </div>
            ))}
            <div className="space-y-3">
              <p className="text-sm font-semibold">Rate new items after</p>
              <div className="flex items-end gap-4">
                {numberField("batch-size", "This many messages", draft.batch.size, (n) => setDraft({ ...draft, batch: { ...draft.batch, size: n } }))}
                {numberField("batch-minutes", "Or this many minutes", draft.batch.minutes, (n) => setDraft({ ...draft, batch: { ...draft.batch, minutes: n } }))}
              </div>
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="slack-channels">Extra Slack channels</Label>
              <Input id="slack-channels" placeholder="C0123ABC, C0456DEF" value={channels ?? ""}
                onChange={(e) => setChannels(e.target.value)} />
              <p className="text-muted-foreground text-sm">Direct messages and mentions are always included.</p>
            </div>
            {isPro && (
              <Button disabled={saving} onClick={() => save({ storage: draft.storage, batch: draft.batch, slack_channels: (channels ?? "").split(",").map((s) => s.trim()).filter(Boolean) })}>Save storage and timing</Button>
            )}
          </fieldset>
        </Panel>
      </Section>

      <Section title="Recent items"
        description={activity ? `${activity.pending_medium.length} waiting for your next chat, ${activity.pending_summary.length} for the daily summary.` : undefined}>
        {!activity ? (
          <ErrorState message="Recent items couldn’t be loaded." onRetry={load} />
        ) : items.length === 0 ? (
          <EmptyState icon={Inbox} title="Nothing yet">New activity from your integrations appears here once alerts are on.</EmptyState>
        ) : (
          <RowList>
            {items.map((it) => {
              const p = it.priority ? PRIORITY[it.priority] : { text: "Waiting to be rated", tone: "neutral" as Tone }
              return (
                <li key={it.id} className="flex items-start gap-4 p-4 text-sm">
                  <div className="min-w-0 flex-1">
                    <p className="font-medium break-words">{it.title}</p>
                    <p className="text-muted-foreground truncate">{appLabel(it.toolkit)}{it.actor && `, from ${it.actor}`}</p>
                    {it.text && <p className="text-muted-foreground mt-1 line-clamp-2 break-words">{it.text}</p>}
                  </div>
                  <Status tone={p.tone}>{p.text}</Status>
                </li>
              )
            })}
          </RowList>
        )}
      </Section>

      <Dialog open={surveyOpen} onOpenChange={setSurveyOpen}>
        <DialogContent className="max-h-[85vh] overflow-y-auto sm:max-w-2xl">
          <DialogHeader>
            <DialogTitle>How important is this to you?</DialogTitle>
            <DialogDescription>
              Your answers decide what interrupts you.{surveyFor && ` ${appLabel(surveyFor)} alerts turn on when you finish.`}
            </DialogDescription>
          </DialogHeader>
          <ol className="divide-y">
            {questions.map((q) => (
              <li key={q.id} className="flex flex-col justify-between gap-2.5 py-3.5 text-sm sm:flex-row sm:items-center sm:gap-6">
                <span>{q.text}</span>
                <Segmented className="shrink-0 self-start sm:self-auto" label={q.text} value={answers[q.id]} options={CHOICES} onChange={(c) => setAnswers({ ...answers, [q.id]: c })} />
              </li>
            ))}
            {Array.from(new Set([...(surveyFor ? [surveyFor] : []), ...toolkits])).map((t) => (
              <li key={`tk-${t}`} className="flex flex-col justify-between gap-2.5 py-3.5 text-sm sm:flex-row sm:items-center sm:gap-6">
                <span>Overall, how important is {appLabel(t)}?</span>
                <Segmented className="shrink-0 self-start sm:self-auto" label={`${appLabel(t)} importance`} value={toolkitAnswers[t]} options={CHOICES}
                  onChange={(c) => setToolkitAnswers({ ...toolkitAnswers, [t]: c })} />
              </li>
            ))}
          </ol>
          <DialogFooter>
            <Button variant="outline" onClick={() => setSurveyOpen(false)}>Cancel</Button>
            <Button disabled={saving} onClick={submitSurvey}>
              {saving && <Loader2 className="animate-spin" />} {surveyFor ? `Save and turn on ${appLabel(surveyFor)}` : "Save priorities"}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  )
}
