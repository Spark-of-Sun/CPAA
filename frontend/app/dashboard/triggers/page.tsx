"use client"

import { useCallback, useEffect, useMemo, useState } from "react"
import { api, TriggerChoice, TriggerException, TriggerItem, TriggerSettings } from "@/lib/api"
import { useGuest } from "@/contexts/guest-context"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Textarea } from "@/components/ui/textarea"
import { Badge } from "@/components/ui/badge"
import { Switch } from "@/components/ui/switch"
import { Separator } from "@/components/ui/separator"
import {
  Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle,
} from "@/components/ui/dialog"
import { toast } from "sonner"
import { Bell, Loader2, Lock, Plus, RotateCcw, Trash2, Moon, Clock, Inbox } from "lucide-react"

const CHOICES: TriggerChoice[] = ["ignore", "low", "medium", "high"]
const CHOICE_STYLE: Record<string, string> = {
  ignore: "bg-muted text-muted-foreground",
  insignificant: "bg-muted text-muted-foreground",
  low: "bg-emerald-500/10 text-emerald-700 dark:text-emerald-400",
  medium: "bg-amber-500/10 text-amber-700 dark:text-amber-400",
  high: "bg-red-500/10 text-red-700 dark:text-red-400",
}

const TOOLKIT_LABELS: Record<string, string> = {
  gmail: "Gmail", googlecalendar: "Google Calendar", googledrive: "Google Drive", googlesheets: "Google Sheets",
  googlemeet: "Google Meet", github: "GitHub", hubspot: "HubSpot", clickup: "ClickUp",
}
const label = (t: string) => TOOLKIT_LABELS[t] ?? t.charAt(0).toUpperCase() + t.slice(1)

type Question = { id: string; text: string }
type SettingsResponse = {
  tier: "free" | "pro"
  settings: TriggerSettings
  connected_toolkits: string[]
  mode: string
}
type Activity = {
  recent: TriggerItem[]
  pending_medium: TriggerItem[]
  pending_summary: TriggerItem[]
  held_messages: number
  window_open: boolean
}

async function errorText(res: Response) {
  try {
    const d = await res.json()
    return typeof d.detail === "string" ? d.detail : JSON.stringify(d.detail)
  } catch {
    return `Request failed (${res.status})`
  }
}

function ChoicePicker({ value, onChange }: { value?: string; onChange: (c: TriggerChoice) => void }) {
  return (
    <div className="flex gap-1 shrink-0">
      {CHOICES.map((c) => (
        <button
          key={c}
          type="button"
          onClick={() => onChange(c)}
          className={`px-2.5 py-1 rounded-md text-xs font-medium border transition-colors ${
            value === c ? `${CHOICE_STYLE[c]} border-current` : "border-border text-muted-foreground hover:bg-muted"
          }`}
        >
          {c}
        </button>
      ))}
    </div>
  )
}

export default function TriggersPage() {
  const { isGuest, requireAuth } = useGuest()
  const [data, setData] = useState<SettingsResponse | null>(null)
  const [questions, setQuestions] = useState<Question[]>([])
  const [activity, setActivity] = useState<Activity | null>(null)
  const [loading, setLoading] = useState(true)
  const [busyToolkit, setBusyToolkit] = useState<string | null>(null)
  const [saving, setSaving] = useState(false)

  // survey dialog
  const [surveyOpen, setSurveyOpen] = useState(false)
  const [surveyFor, setSurveyFor] = useState<string | null>(null) // toolkit to enable after the survey
  const [answers, setAnswers] = useState<Record<string, TriggerChoice>>({})
  const [toolkitAnswers, setToolkitAnswers] = useState<Record<string, TriggerChoice>>({})

  // editable copy of settings
  const [draft, setDraft] = useState<TriggerSettings | null>(null)

  const load = useCallback(async () => {
    try {
      const [s, q, a] = await Promise.all([api.getTriggerSettings(), api.getTriggerSurvey(), api.getTriggerActivity()])
      if (s.ok) {
        const d: SettingsResponse = await s.json()
        setData(d)
        setDraft(d.settings)
      }
      if (q.ok) setQuestions((await q.json()).questions || [])
      if (a.ok) setActivity(await a.json())
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    if (!isGuest) load()
    else setLoading(false)
  }, [isGuest, load])

  const isPro = data?.tier === "pro"
  const surveyDone = useMemo(
    () => !!data && questions.length > 0 && questions.every((q) => data.settings.survey.answers?.[q.id]),
    [data, questions],
  )

  const openSurvey = (toolkit: string | null) => {
    if (!data) return
    setAnswers({ ...(data.settings.survey.answers || {}) })
    setToolkitAnswers({ ...(data.settings.survey.toolkits || {}) })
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
      toast.success(`Triggers on for ${label(toolkit)}`)
      await load()
    } finally {
      setBusyToolkit(null)
    }
  }

  const toggle = async (toolkit: string, on: boolean) => {
    if (isGuest) {
      requireAuth(undefined, { title: "Sign in to use triggers", action: "turn on alerts for your connected apps" })
      return
    }
    if (!data) return
    if (!on) {
      setBusyToolkit(toolkit)
      const res = await api.disableTriggers(toolkit)
      setBusyToolkit(null)
      if (!res.ok) toast.error(await errorText(res))
      else toast.success(`Triggers off for ${label(toolkit)}`)
      await load()
      return
    }
    // survey must be complete (general questions + this toolkit) before turning on
    if (!surveyDone || !data.settings.survey.toolkits?.[toolkit]) {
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
      toast.error(`Tell us how important ${label(surveyFor)} is`)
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
      await load()
    } finally {
      setSaving(false)
    }
  }

  const setExc = (kind: "emails" | "phrases", list: TriggerException[]) =>
    draft && setDraft({ ...draft, exceptions: { ...draft.exceptions, [kind]: list } })

  if (loading) {
    return (
      <div className="flex items-center justify-center py-24 text-muted-foreground">
        <Loader2 className="size-5 animate-spin mr-2" /> Loading triggers…
      </div>
    )
  }

  if (isGuest || !data || !draft) {
    return (
      <div className="max-w-3xl mx-auto py-16 text-center space-y-3">
        <Bell className="size-10 mx-auto text-muted-foreground" />
        <h1 className="text-2xl font-bold">Triggers</h1>
        <p className="text-muted-foreground">Sign in to get WhatsApp alerts from your connected apps.</p>
      </div>
    )
  }

  const toolkits = Array.from(new Set([...data.connected_toolkits, ...Object.keys(data.settings.toolkits || {})])).sort()

  return (
    <div className="max-w-4xl mx-auto space-y-8 pb-16">
      <div className="flex items-start justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold flex items-center gap-2">
            <Bell className="size-6" /> Triggers
          </h1>
          <p className="text-sm text-muted-foreground mt-1">
            New activity in your apps is rated by priority. High → WhatsApp right away, medium → next time you chat,
            low → daily summary.
          </p>
        </div>
        <div className="flex items-center gap-2 shrink-0">
          <Badge variant="outline" className="uppercase">{data.tier}</Badge>
          <Button variant="outline" size="sm" onClick={() => openSurvey(null)}>
            <RotateCcw className="size-4 mr-1.5" /> {surveyDone ? "Redo survey" : "Take survey"}
          </Button>
        </div>
      </div>

      {/* Toolkits */}
      <section className="space-y-3">
        <h2 className="font-semibold">Apps</h2>
        {toolkits.length === 0 && (
          <p className="text-sm text-muted-foreground">Connect an app on the Integrations page first.</p>
        )}
        <div className="grid sm:grid-cols-2 gap-3">
          {toolkits.map((t) => {
            const on = !!data.settings.toolkits?.[t]?.enabled
            const imp = data.settings.survey.toolkits?.[t]
            return (
              <div key={t} className="flex items-center justify-between p-4 rounded-xl border bg-card">
                <div>
                  <p className="font-medium">{label(t)}</p>
                  <p className="text-xs text-muted-foreground">
                    {on ? `${data.settings.toolkits[t].trigger_ids.length} trigger(s) on` : "off"}
                    {imp && <> · importance <span className={`px-1.5 rounded ${CHOICE_STYLE[imp]}`}>{imp}</span></>}
                  </p>
                </div>
                {busyToolkit === t ? (
                  <Loader2 className="size-4 animate-spin" />
                ) : (
                  <Switch checked={on} onCheckedChange={(v) => toggle(t, v)} />
                )}
              </div>
            )
          })}
        </div>
      </section>

      <Separator />

      {/* Exceptions + rules */}
      <section className="space-y-4">
        <div>
          <h2 className="font-semibold">Exceptions</h2>
          <p className="text-sm text-muted-foreground">Always use this priority, no matter what the rating says.</p>
        </div>
        {(["emails", "phrases"] as const).map((kind) => (
          <div key={kind} className="space-y-2">
            <p className="text-sm font-medium">{kind === "emails" ? "Senders (email or name)" : "Phrases"}</p>
            {draft.exceptions[kind].map((e, i) => (
              <div key={i} className="flex flex-wrap items-center gap-2">
                <Input
                  className="flex-1 min-w-48"
                  value={e.value}
                  placeholder={kind === "emails" ? "boss@company.com" : "invoice overdue"}
                  onChange={(ev) => {
                    const list = [...draft.exceptions[kind]]
                    list[i] = { ...e, value: ev.target.value }
                    setExc(kind, list)
                  }}
                />
                <ChoicePicker
                  value={e.priority}
                  onChange={(c) => {
                    const list = [...draft.exceptions[kind]]
                    list[i] = { ...e, priority: c }
                    setExc(kind, list)
                  }}
                />
                <Button variant="ghost" size="icon" onClick={() => setExc(kind, draft.exceptions[kind].filter((_, j) => j !== i))}>
                  <Trash2 className="size-4" />
                </Button>
              </div>
            ))}
            <Button variant="outline" size="sm" onClick={() => setExc(kind, [...draft.exceptions[kind], { value: "", priority: "high" }])}>
              <Plus className="size-4 mr-1" /> Add {kind === "emails" ? "sender" : "phrase"}
            </Button>
          </div>
        ))}
        <div className="space-y-2">
          <p className="text-sm font-medium">Anything else the rater should know</p>
          <Textarea
            value={draft.rules_text}
            maxLength={1000}
            placeholder="e.g. Anything about the Acme launch is high priority this month."
            onChange={(e) => setDraft({ ...draft, rules_text: e.target.value })}
          />
        </div>
        <Button disabled={saving} onClick={() => save({ exceptions: draft.exceptions, rules_text: draft.rules_text })}>
          {saving && <Loader2 className="size-4 animate-spin mr-1.5" />} Save exceptions
        </Button>
      </section>

      <Separator />

      {/* Schedule */}
      <section className="space-y-4">
        <h2 className="font-semibold flex items-center gap-2"><Clock className="size-4" /> Daily summary & quiet hours</h2>
        <div className="flex flex-wrap gap-4">
          <label className="text-sm space-y-1">
            <span className="block font-medium">Summary time</span>
            <Input type="time" value={draft.summary_time} onChange={(e) => setDraft({ ...draft, summary_time: e.target.value })} />
          </label>
          <label className="text-sm space-y-1">
            <span className="block font-medium">Time zone</span>
            <Input value={draft.timezone} onChange={(e) => setDraft({ ...draft, timezone: e.target.value })} />
          </label>
        </div>
        <div className="space-y-2">
          <p className="text-sm font-medium flex items-center gap-1.5"><Moon className="size-4" /> Do not message me (urgent alerts still come through)</p>
          {draft.quiet_hours.map((w, i) => (
            <div key={i} className="flex items-center gap-2">
              <Input type="time" className="w-36" value={w.start} onChange={(e) => {
                const q = [...draft.quiet_hours]; q[i] = { ...w, start: e.target.value }; setDraft({ ...draft, quiet_hours: q })
              }} />
              <span className="text-sm text-muted-foreground">to</span>
              <Input type="time" className="w-36" value={w.end} onChange={(e) => {
                const q = [...draft.quiet_hours]; q[i] = { ...w, end: e.target.value }; setDraft({ ...draft, quiet_hours: q })
              }} />
              <Button variant="ghost" size="icon" onClick={() => setDraft({ ...draft, quiet_hours: draft.quiet_hours.filter((_, j) => j !== i) })}>
                <Trash2 className="size-4" />
              </Button>
            </div>
          ))}
          <Button variant="outline" size="sm" onClick={() => setDraft({ ...draft, quiet_hours: [...draft.quiet_hours, { start: "22:00", end: "07:00" }] })}>
            <Plus className="size-4 mr-1" /> Add quiet period
          </Button>
        </div>
        <Button disabled={saving} onClick={() => save({ summary_time: draft.summary_time, timezone: draft.timezone, quiet_hours: draft.quiet_hours })}>
          Save schedule
        </Button>
      </section>

      <Separator />

      {/* Pro */}
      <section className="space-y-4">
        <h2 className="font-semibold flex items-center gap-2">
          Storage & batching {!isPro && <Badge variant="outline" className="gap-1"><Lock className="size-3" /> Pro</Badge>}
        </h2>
        <p className="text-sm text-muted-foreground">
          Items are kept while they are among the newest N or newer than T minutes, whichever keeps more.
          New items from all apps are ranked together at this interval; VIP senders and phrases skip the wait.
        </p>
        <fieldset disabled={!isPro} className="grid sm:grid-cols-2 gap-4 disabled:opacity-60">
          {(["item", "chat"] as const).map((k) => (
            <div key={k} className="space-y-2 p-4 rounded-xl border">
              <p className="text-sm font-medium">{k === "item" ? "Email, issues, files…" : "Chat messages"}</p>
              <div className="flex gap-2">
                <label className="text-xs flex-1">Keep newest
                  <Input type="number" value={draft.storage[k].count} onChange={(e) =>
                    setDraft({ ...draft, storage: { ...draft.storage, [k]: { ...draft.storage[k], count: Number(e.target.value) } } })} />
                </label>
                <label className="text-xs flex-1">or last (min)
                  <Input type="number" value={draft.storage[k].minutes} onChange={(e) =>
                    setDraft({ ...draft, storage: { ...draft.storage, [k]: { ...draft.storage[k], minutes: Number(e.target.value) } } })} />
                </label>
              </div>
            </div>
          ))}
          <div className="space-y-2 p-4 rounded-xl border">
            <p className="text-sm font-medium">Ranking batch</p>
            <div className="flex gap-2">
              <label className="text-xs flex-1">Messages
                <Input type="number" value={draft.batch.size} onChange={(e) => setDraft({ ...draft, batch: { ...draft.batch, size: Number(e.target.value) } })} />
              </label>
              <label className="text-xs flex-1">or minutes
                <Input type="number" value={draft.batch.minutes} onChange={(e) => setDraft({ ...draft, batch: { ...draft.batch, minutes: Number(e.target.value) } })} />
              </label>
            </div>
          </div>
          <div className="space-y-2 p-4 rounded-xl border">
            <p className="text-sm font-medium">Extra Slack channels (besides DMs & @mentions)</p>
            <Input
              placeholder="C0123ABC, C0456DEF"
              value={draft.slack_channels.join(", ")}
              onChange={(e) => setDraft({ ...draft, slack_channels: e.target.value.split(",").map((s) => s.trim()).filter(Boolean) })}
            />
          </div>
        </fieldset>
        {isPro && (
          <Button disabled={saving} onClick={() => save({ storage: draft.storage, batch: draft.batch, slack_channels: draft.slack_channels })}>
            Save storage & batching
          </Button>
        )}
      </section>

      <Separator />

      {/* Activity */}
      <section className="space-y-3">
        <h2 className="font-semibold flex items-center gap-2"><Inbox className="size-4" /> Activity</h2>
        {activity && (
          <>
            <div className="flex flex-wrap gap-2 text-xs">
              <Badge variant="outline">{activity.pending_medium.length} for next chat</Badge>
              <Badge variant="outline">{activity.pending_summary.length} for daily summary</Badge>
              {activity.held_messages > 0 && (
                <Badge variant="outline" className="text-amber-600">
                  {activity.held_messages} message(s) waiting: send any WhatsApp message to receive them
                </Badge>
              )}
              {!activity.window_open && data.mode === "production" && (
                <Badge variant="outline" className="text-amber-600">WhatsApp alerts paused: message the agent to resume</Badge>
              )}
            </div>
            {[...activity.pending_medium, ...activity.pending_summary].length === 0 && activity.recent.length === 0 ? (
              <p className="text-sm text-muted-foreground">Nothing yet.</p>
            ) : (
              <ul className="divide-y rounded-xl border">
                {[...activity.pending_medium, ...activity.pending_summary, ...activity.recent]
                  .filter((it, i, arr) => arr.findIndex((x) => x.id === it.id) === i)
                  .slice(0, 30)
                  .map((it) => (
                    <li key={it.id} className="p-3 text-sm flex items-start gap-3">
                      <span className={`px-1.5 py-0.5 rounded text-[10px] font-medium shrink-0 ${CHOICE_STYLE[it.priority || "insignificant"]}`}>
                        {it.priority || "stored"}
                      </span>
                      <div className="min-w-0">
                        <p className="truncate"><span className="font-medium">{label(it.toolkit)}</span> · {it.title}</p>
                        <p className="text-xs text-muted-foreground truncate">{it.actor} {it.text && `— ${it.text}`}</p>
                      </div>
                    </li>
                  ))}
              </ul>
            )}
          </>
        )}
      </section>

      {/* Survey */}
      <Dialog open={surveyOpen} onOpenChange={setSurveyOpen}>
        <DialogContent className="max-w-2xl max-h-[85vh] overflow-y-auto">
          <DialogHeader>
            <DialogTitle>How important is this to you?</DialogTitle>
            <DialogDescription>
              Your answers decide what interrupts you. {surveyFor ? `Triggers for ${surveyFor} turn on when you finish.` : ""}
            </DialogDescription>
          </DialogHeader>
          <ol className="space-y-4">
            {questions.map((q, i) => (
              <li key={q.id} className="flex flex-col sm:flex-row sm:items-center gap-2 justify-between">
                <span className="text-sm">{i + 1}. {q.text}</span>
                <ChoicePicker value={answers[q.id]} onChange={(c) => setAnswers({ ...answers, [q.id]: c })} />
              </li>
            ))}
            {Array.from(new Set([...(surveyFor ? [surveyFor] : []), ...toolkits])).map((t) => (
              <li key={`tk-${t}`} className="flex flex-col sm:flex-row sm:items-center gap-2 justify-between">
                <span className="text-sm">Overall, how important is <b>{label(t)}</b>?</span>
                <ChoicePicker value={toolkitAnswers[t]} onChange={(c) => setToolkitAnswers({ ...toolkitAnswers, [t]: c })} />
              </li>
            ))}
          </ol>
          <DialogFooter>
            <Button variant="outline" onClick={() => setSurveyOpen(false)}>Cancel</Button>
            <Button disabled={saving} onClick={submitSurvey}>
              {saving && <Loader2 className="size-4 animate-spin mr-1.5" />}
              {surveyFor ? `Save & turn on ${label(surveyFor)}` : "Save"}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  )
}
