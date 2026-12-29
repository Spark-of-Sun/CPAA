"use client"

import { FormEvent, useCallback, useEffect, useState } from "react"
import { api, KnowledgeHit, Note, NoteSpace } from "@/lib/api"
import { recall, useRemembered } from "@/lib/remember"
import { errorText, NETWORK_ERROR } from "@/lib/errors"
import { useGuest } from "@/contexts/guest-context"
import { ConfirmDialog, EmptyState, ErrorState, Loading, PageHeader, Panel, RowList, Section, Status } from "@/components/dashboard/page"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { NativeSelect } from "@/components/ui/native-select"
import { Textarea } from "@/components/ui/textarea"
import { toast } from "sonner"
import { BookOpen, Loader2, Trash2 } from "lucide-react"

const SPACE_LABEL = { company: "Company", project: "Project", activity: "Recent message" }

export default function KnowledgePage() {
  const { isGuest, requireAuth } = useGuest()
  const [notes, setNotes] = useRemembered<Note[]>("notes", [])
  const [loading, setLoading] = useState(() => !recall("notes"))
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
  }, [setNotes])

  useEffect(() => {
    if (isGuest) setLoading(false)
    else load()
  }, [isGuest, load])

  const add = async (e: FormEvent) => {
    e.preventDefault()
    if (!requireAuth(undefined, { title: "Sign in to add notes", action: "save notes for your assistant" })) return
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
      toast.error(NETWORK_ERROR)
    } finally {
      setSaving(false)
    }
  }

  const search = async (e: FormEvent) => {
    e.preventDefault()
    if (!requireAuth(undefined, { title: "Sign in to search", action: "search your knowledge base" })) return
    setSearching(true)
    try {
      const res = await api.searchKnowledge(query)
      if (res.ok) setHits((await res.json()).results)
      else toast.error(await errorText(res))
    } catch {
      toast.error(NETWORK_ERROR)
    } finally {
      setSearching(false)
    }
  }

  const remove = async (note: Note) => {
    try {
      const res = await api.deleteNote(note.id)
      if (res.ok) toast.success("Note deleted")
      else toast.error(await errorText(res))
    } catch {
      toast.error(NETWORK_ERROR)
    }
    load()
  }

  return (
    <div className="max-w-3xl space-y-10">
      <PageHeader title="Knowledge" description="Kai looks here before answering questions about your work. Recent emails and messages from your alerts are searchable for 30 days." />

      <div className="space-y-4">
        <form onSubmit={search} className="flex gap-2">
          <Input type="search" aria-label="Search your knowledge" placeholder="Search by meaning, for example “budget figures”" value={query} onChange={(e) => setQuery(e.target.value)} />
          <Button type="submit" variant="outline" disabled={searching || !query.trim()}>
            {searching && <Loader2 className="animate-spin" />} Search
          </Button>
        </form>
        {hits && (
          <div aria-live="polite" className="space-y-3">
            <div className="flex items-center justify-between">
              <h2 className="font-semibold">{hits.length ? "Best matches" : "Nothing found"}</h2>
              <Button size="sm" variant="ghost" onClick={() => setHits(null)}>Close results</Button>
            </div>
            {hits.length > 0 && (
              <RowList>
                {hits.map((h, i) => (
                  <li key={i} className="anim-row space-y-1 p-4 text-sm">
                    <p className="flex flex-wrap items-center gap-2 font-medium break-words">{h.title} <Status>{SPACE_LABEL[h.space]}</Status></p>
                    {h.actor && <p className="text-muted-foreground">From {h.actor}</p>}
                    <p className="text-muted-foreground line-clamp-3 break-words">{h.text}</p>
                  </li>
                ))}
              </RowList>
            )}
          </div>
        )}
      </div>

      <Section title="Add a note">
        <Panel>
          <form onSubmit={add} className="space-y-4">
            <div className="grid gap-4 sm:grid-cols-[1fr_10rem]">
              <div className="space-y-1.5">
                <Label htmlFor="note-title">Title</Label>
                <Input id="note-title" placeholder="Leave policy" value={title} maxLength={200} onChange={(e) => setTitle(e.target.value)} />
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="note-space">About</Label>
                <NativeSelect id="note-space" className="block" value={space} onChange={(e) => setSpace(e.target.value as NoteSpace)}>
                  <option value="company">Company</option>
                  <option value="project">Project</option>
                </NativeSelect>
              </div>
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="note-text">What Kai should know</Label>
              <Textarea id="note-text" className="max-h-96" rows={5} value={text} maxLength={50000} onChange={(e) => setText(e.target.value)} />
            </div>
            <Button type="submit" disabled={saving || !title.trim() || !text.trim()}>
              {saving && <Loader2 className="animate-spin" />} Save note
            </Button>
          </form>
        </Panel>
      </Section>

      <Section title="Your notes">
        {loading ? (
          <Loading label="Loading notes" />
        ) : failed ? (
          <ErrorState message="Your notes couldn’t be loaded." onRetry={load} />
        ) : notes.length === 0 ? (
          <EmptyState icon={BookOpen} title="No notes yet">Add company policies, project details or contacts above.</EmptyState>
        ) : (
          <RowList>
            {notes.map((n) => (
              <li key={n.id} className="anim-row flex items-start gap-3 p-4">
                <div className="min-w-0 flex-1 space-y-1">
                  <p className="flex flex-wrap items-center gap-2 font-medium break-words">{n.title} <Status>{SPACE_LABEL[n.space]}</Status></p>
                  <p className="text-muted-foreground line-clamp-3 text-sm break-words whitespace-pre-line">{n.text}</p>
                </div>
                <ConfirmDialog
                  trigger={<Button size="icon-sm" variant="ghost" aria-label={`Delete ${n.title}`}><Trash2 /></Button>}
                  title={`Delete “${n.title}”?`} description="Kai will no longer use this note. This can’t be undone."
                  confirmLabel="Delete note" onConfirm={() => remove(n)} />
              </li>
            ))}
          </RowList>
        )}
      </Section>
    </div>
  )
}
