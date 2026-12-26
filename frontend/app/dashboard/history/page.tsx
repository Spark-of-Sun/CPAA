"use client"

import { useCallback, useEffect, useState } from "react"
import { api, ChatMessage } from "@/lib/api"
import { useRemembered } from "@/lib/remember"
import { useGuest } from "@/contexts/guest-context"
import { ConfirmDialog, EmptyState, ErrorState, Loading, PageHeader } from "@/components/dashboard/page"
import { Button } from "@/components/ui/button"
import { cn } from "@/lib/utils"
import { toast } from "sonner"
import { MessagesSquare } from "lucide-react"

const PAGE = 50

export default function HistoryPage() {
  const { isGuest } = useGuest()
  const [messages, setMessages] = useRemembered<ChatMessage[]>("history", []) // newest first
  const [loading, setLoading] = useState(true)
  const [failed, setFailed] = useState(false)
  const [more, setMore] = useState(false)

  const load = useCallback(async (before?: number) => {
    setLoading(true)
    try {
      const res = await api.getConversations(before)
      if (!res.ok) throw new Error()
      const rows: ChatMessage[] = (await res.json()).messages
      setMessages((old) => (before ? [...old, ...rows] : rows))
      setMore(rows.length === PAGE)
      setFailed(false)
    } catch {
      setFailed(true)
    } finally {
      setLoading(false)
    }
  }, [setMessages])

  useEffect(() => {
    if (isGuest) setLoading(false)
    else load()
  }, [isGuest, load])

  const clear = async () => {
    try {
      const res = await api.deleteConversations()
      if (!res.ok) throw new Error()
      setMessages([])
      setMore(false)
      toast.success("WhatsApp chat history deleted")
    } catch {
      toast.error("Your history couldn\u2019t be deleted. Please try again.")
    }
  }

  return (
    <div className="max-w-3xl space-y-8">
      <PageHeader
        title="WhatsApp chat history"
        description="Your WhatsApp conversations with Kai, stored encrypted and removed after a year."
        actions={messages.length > 0 && (
          <ConfirmDialog
            trigger={<Button variant="outline" size="sm">Delete history</Button>}
            title="Delete your whole WhatsApp chat history?"
            description="Kai also forgets the current conversation. Memories and tasks are kept. This can’t be undone."
            confirmLabel="Delete history" onConfirm={clear} />
        )}
      />

      {!loading && !failed && more && <Button variant="outline" size="sm" onClick={() => load(messages.at(-1)?.id)}>Show older messages</Button>}
      {loading && <Loading label="Loading messages" />}
      {failed && !loading && <ErrorState message="Your history couldn’t be loaded." onRetry={() => load(messages.at(-1)?.id)} />}
      {!loading && !failed && messages.length === 0 && (
        <EmptyState icon={MessagesSquare} title="No conversations yet">
          {isGuest ? "Sign in to see your conversations." : "Say hi to Kai on WhatsApp and it will show up here."}
        </EmptyState>
      )}
      <ol className="space-y-3">
        {[...messages].reverse().map((m) => (
          <li key={m.id} className={cn("flex", m.role === "user" && "justify-end")}>
            <div className={cn("max-w-[85%] rounded-2xl px-4 py-2.5 text-[0.9375rem] sm:max-w-[75%]",
              m.role === "user" ? "bg-bubble rounded-br-sm" : "bg-muted rounded-bl-sm")}>
              <span className="sr-only">{m.role === "user" ? "You: " : "Kai: "}</span>
              <p className="break-words whitespace-pre-line">{m.content}</p>
              <time dateTime={m.created_at} className="mt-1 block text-xs opacity-80">
                {new Date(m.created_at).toLocaleString(undefined, { day: "numeric", month: "short", hour: "numeric", minute: "2-digit" })}
              </time>
            </div>
          </li>
        ))}
      </ol>
    </div>
  )
}
