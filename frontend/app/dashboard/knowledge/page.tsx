"use client"

import { FormEvent, useCallback, useEffect, useState } from "react"
import { api, KnowledgeHit, Note, NoteSpace } from "@/lib/api"
import { useGuest } from "@/contexts/guest-context"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Textarea } from "@/components/ui/textarea"
import { Badge } from "@/components/ui/badge"
import { toast } from "sonner"
import { BookOpen, Loader2, Plus, Search, Trash2 } from "lucide-react"

const SPACE_LABEL = { company: "Company", project: "Project", activity: "Recent message" }

async function errorText(res: Response) {
  try {
    const d = await res.json()
    return typeof d.detail === "string" ? d.detail : "Something went wrong"
  } catch {
    return `Request failed (${res.status})`
  }
}

export default function KnowledgePage() {
  const { isGuest, requireAuth } = useGuest()
  const [notes, setNotes] = useState<Note[]>([])
  const [loading, setLoading] = useState(true)
  const [failed, setFailed] = useState(false)
  const [saving, setSaving] = useState(false)
  const [space, setSpace] = useState<NoteSpace>("company")
  const [title, setTitle] = useState("")
  const [text, setText] = useState("")
  const [query, setQuery] = useState("")
  const [searching, setSearching] = useState(false)
  const [hits, setHits] = useState<KnowledgeHit[] | null>(null)

  const load = useCallback(async () => {
    try {
      const res = await api.getNotes()
      setFailed(!res.ok)
      if (res.ok) setNotes((await res.json()).notes)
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

  const add = async (e: FormEvent) => {
    e.preventDefault()
    if (!requireAuth(undefined, { title: "Sign In to Add Knowledge", action: "save notes for your assistant" })) return
    setSaving(true)
    try {
      const res = await api.addNote({ space, title, text })
      if (!res.ok) {
        toast.error(await errorText(res))
        return
      }
      setTitle("")
      setText("")
      toast.success("Note saved")
      load()
    } catch {
      toast.error("Network error. Please try again.")
    } finally {
      setSaving(false)
    }
  }

  const search = async (e: FormEvent) => {
    e.preventDefault()
    if (!requireAuth(undefined, { title: "Sign In to Search", action: "search your knowledge base" })) return
    setSearching(true)
    try {
      const res = await api.searchKnowledge(query)
      if (res.ok) setHits((await res.json()).results)
      else toast.error(await errorText(res))
    } catch {
      toast.error("Network error. Please try again.")
    } finally {
      setSearching(false)
    }
  }

  const remove = async (note: Note) => {
    if (!window.confirm(`Delete “${note.title}”? This can\u2019t be undone.`)) return
    try {
      const res = await api.deleteNote(note.id)
      if (res.ok) toast.success("Note deleted")
      else toast.error(await errorText(res))
    } catch {
      toast.error("Network error. Please try again.")
    }
    load()
  }

  return (
    <div className="max-w-3xl space-y-6">
      <div>
        <h1 className="text-3xl font-extrabold tracking-tight">Knowledge Base</h1>
        <p className="text-muted-foreground mt-1 text-sm">
          Kai looks here before answering questions about your work. Recent emails and messages from your alerts are searchable for 30 days.
        </p>
      </div>

      <form onSubmit={search} className="flex gap-2">
        <Input aria-label="Search" placeholder="Search by meaning, e.g. “budget figures”" value={query} onChange={(e) => setQuery(e.target.value)} />
        <Button type="submit" variant="outline" disabled={searching || !query.trim()}>
          {searching ? <Loader2 className="size-4 animate-spin" /> : <Search className="size-4" />} Search
        </Button>
      </form>
      {hits && (
        <section className="rounded-2xl border border-border/70 bg-card/40 p-4 space-y-3" aria-live="polite">
          <div className="flex items-center justify-between">
            <h2 className="text-sm font-semibold">{hits.length ? "Best matches" : "Nothing found"}</h2>
            <Button size="sm" variant="ghost" onClick={() => setHits(null)}>Close</Button>
          </div>
          {hits.map((h, i) => (
            <div key={i} className="text-sm space-y-0.5">
              <p className="font-medium break-words">{h.title} <Badge variant="secondary">{SPACE_LABEL[h.space]}</Badge></p>
              {h.actor && <p className="text-xs text-muted-foreground">From {h.actor}</p>}
              <p className="text-xs text-muted-foreground line-clamp-3 break-words">{h.text}</p>
            </div>
          ))}
        </section>
      )}

      <form onSubmit={add} className="rounded-2xl border border-border/70 bg-card/40 p-4 space-y-2">
        <div className="flex gap-2">
          <select aria-label="Type of note" value={space} onChange={(e) => setSpace(e.target.value as NoteSpace)}
            className="h-9 rounded-md border border-input bg-background px-3 text-sm">
            <option value="company">Company</option>
            <option value="project">Project</option>
          </select>
          <Input aria-label="Title" placeholder="Title, e.g. Leave policy" value={title} maxLength={200} onChange={(e) => setTitle(e.target.value)} />
        </div>
        <Textarea aria-label="Text" placeholder="Paste or write what Kai should know" rows={5} value={text} maxLength={50000} onChange={(e) => setText(e.target.value)} />
        <div className="flex justify-end">
          <Button type="submit" disabled={saving || !title.trim() || !text.trim()}>
            {saving ? <Loader2 className="size-4 animate-spin" /> : <Plus className="size-4" />} Save note
          </Button>
        </div>
      </form>

      {loading ? (
        <div className="flex h-32 items-center justify-center"><Loader2 className="size-6 animate-spin text-muted-foreground" /></div>
      ) : failed ? (
        <div className="rounded-2xl border border-border p-8 text-center text-sm text-muted-foreground space-y-3">
          <p>Your notes couldn&apos;t be loaded.</p>
          <Button variant="outline" size="sm" onClick={load}>Try again</Button>
        </div>
      ) : notes.length === 0 ? (
        <div className="rounded-2xl border border-dashed border-border p-10 text-center text-sm text-muted-foreground">
          <BookOpen className="size-6 mx-auto mb-2" />
          No notes yet. Add your company policies, project details or contacts above.
        </div>
      ) : (
        <ul className="rounded-2xl border border-border/70 bg-card/40 divide-y divide-border/60">
          {notes.map((n) => (
            <li key={n.id} className="flex items-start gap-3 p-4">
              <div className="min-w-0 flex-1 space-y-1">
                <p className="text-sm font-medium break-words">{n.title} <Badge variant="secondary">{SPACE_LABEL[n.space]}</Badge></p>
                <p className="text-xs text-muted-foreground whitespace-pre-line line-clamp-3 break-words">{n.text}</p>
              </div>
              <Button size="icon" variant="ghost" aria-label={`Delete ${n.title}`} onClick={() => remove(n)}>
                <Trash2 className="size-4" />
              </Button>
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}
