import type { Task, TaskPriority } from "@/lib/api"
import type { Tone } from "@/components/dashboard/page"

export const PRIORITY_TONE: Record<TaskPriority, Tone> = { low: "neutral", medium: "neutral", high: "strong" }

/** A task without a time belongs to a calendar day, whatever zone this browser is in. */
export const dueMoment = (t: Task) => (!t.due_has_time && t.due_day ? new Date(`${t.due_day}T12:00`) : new Date(t.due_at ?? ""))

export function dueText(t: Task) {
  if (!t.due_at) return null
  return dueMoment(t).toLocaleString(undefined, t.due_has_time
    ? { weekday: "short", day: "numeric", month: "short", hour: "numeric", minute: "2-digit" }
    : { weekday: "short", day: "numeric", month: "short" })
}

export const isOverdue = (t: Task) => t.status === "open" && !!t.due_at && new Date(t.due_at) < new Date()
