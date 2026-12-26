import type { AuditEntry } from "@/lib/api"
import type { Tone } from "@/components/dashboard/page"

const LABELS: Record<string, string> = {
  login: "Signed in",
  logout: "Signed out",
  "whatsapp.link": "Linked WhatsApp",
  "whatsapp.unlink": "Unlinked WhatsApp",
  "tool.connect": "Started connecting an integration",
  "app.request_withdrawn": "Withdrew an integration request",
  "app.request": "Requested an integration",
  "tool.disconnect": "Disconnected an integration",
  "memory.delete": "Deleted a memory",
  "memory.delete_all": "Deleted all memories",
  "knowledge.add": "Added a knowledge note",
  "knowledge.delete": "Deleted a knowledge note",
  "history.delete": "Deleted WhatsApp chat history",
  "chat.delete": "Deleted a web chat",
  "alert.urgent": "Urgent alert",
}
const OUTCOMES: Record<string, { text: string; tone: Tone }> = {
  success: { text: "Done", tone: "success" },
  failed: { text: "Failed", tone: "danger" },
  held: { text: "Asked for approval", tone: "attention" },
  cancelled: { text: "Cancelled", tone: "neutral" },
}

export const outcomeOf = (e: AuditEntry) => e.action === "alert.urgent" && e.outcome === "held"
  ? { text: "Waiting to be delivered", tone: "attention" as Tone } : OUTCOMES[e.outcome] ?? { text: e.outcome, tone: "neutral" as Tone }

/** "agent.GMAIL_SEND_EMAIL" -> "Gmail: send email" */
export function describeAudit(e: AuditEntry) {
  if (LABELS[e.action]) return LABELS[e.action]
  const [app, ...words] = e.action.replace(/^agent\./, "").split("_")
  const name = { GOOGLECALENDAR: "Google Calendar", GOOGLEDRIVE: "Google Drive" }[app] ?? app.slice(0, 1) + app.slice(1).toLowerCase()
  return words.length ? `${name}: ${words.join(" ").toLowerCase()}` : name
}
