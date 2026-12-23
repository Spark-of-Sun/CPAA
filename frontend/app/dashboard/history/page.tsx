"use client"

import { useCallback, useEffect, useState } from "react"
import { api, ChatMessage } from "@/lib/api"
import { useGuest } from "@/contexts/guest-context"
import { Button } from "@/components/ui/button"
import { toast } from "sonner"
import { Loader2, MessagesSquare, Trash2 } from "lucide-react"

const PAGE = 50

export default function HistoryPage() {
  const { isGuest } = useGuest()
  const [messages, setMessages] = useState<ChatMessage[]>([]) // newest first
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
  }, [])

  useEffect(() => {
    if (isGuest) setLoading(false)
    else load()
  }, [isGuest, load])

  const clear = async () => {
    if (!window.confirm("Delete your whole chat history? Kai also forgets the current conversation. Memories and tasks are kept.")) return
    try {
      const res = await api.deleteConversations()
      if (!res.ok) throw new Error()
      setMessages([])
      setMore(false)
      toast.success("Chat history deleted")
    } catch {
      toast.error("Your history couldn\u2019t be deleted. Please try again.")
    }
  }

  return (
    <div className="max-w-3xl space-y-6">
      <div className="flex items-start justify-between gap-4">
        <div>
          <h1 className="text-3xl font-extrabold tracking-tight">Chat History</h1>
          <p className="text-muted-foreground mt-1 text-sm">Your WhatsApp conversations with Kai, stored encrypted and removed after a year.</p>
        </div>
        {messages.length > 0 && (
          <Button variant="outline" size="sm" onClick={clear}><Trash2 className="size-4" /> Delete all</Button>
        )}
      </div>

      {!loading && more && <Button variant="outline" size="sm" onClick={() => load(messages.at(-1)?.id)}>Show older</Button>}
      {loading && <div className="flex h-24 items-center justify-center"><Loader2 className="size-6 animate-spin text-muted-foreground" /></div>}
      {failed && !loading && (
        <div className="rounded-2xl border border-border p-8 text-center text-sm text-muted-foreground space-y-3">
          <p>Your history couldn&apos;t be loaded.</p>
          <Button variant="outline" size="sm" onClick={() => load(messages.at(-1)?.id)}>Try again</Button>
        </div>
      )}
      {!loading && !failed && messages.length === 0 && (
        <div className="rounded-2xl border border-dashed border-border p-10 text-center text-sm text-muted-foreground">
          <MessagesSquare className="size-6 mx-auto mb-2" />
          {isGuest ? "Sign in to see your conversations." : "No conversations yet. Say hi to Kai on WhatsApp."}
        </div>
      )}
      <ol className="space-y-3">
        {[...messages].reverse().map((m) => (
          <li key={m.id} className={`flex ${m.role === "user" ? "justify-end" : "justify-start"}`}>
            <div className={`max-w-[85%] rounded-2xl px-4 py-2 text-sm ${m.role === "user" ? "bg-emerald-600/15" : "bg-muted"}`}>
              <span className="sr-only">{m.role === "user" ? "You: " : "Kai: "}</span>
              <p className="whitespace-pre-line break-words">{m.content}</p>
              <time dateTime={m.created_at} className="block text-[11px] text-muted-foreground mt-1">{new Date(m.created_at).toLocaleString()}</time>
            </div>
          </li>
        ))}
      </ol>
    </div>
  )
}
