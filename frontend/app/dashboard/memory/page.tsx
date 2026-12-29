"use client"

import { useCallback, useEffect, useMemo, useRef, useState } from "react"
import { api, Memory } from "@/lib/api"
import { recall, useRemembered } from "@/lib/remember"
import { errorText, NETWORK_ERROR } from "@/lib/errors"
import { useGuest } from "@/contexts/guest-context"
import { ConfirmDialog, EmptyState, ErrorState, Loading, PageHeader, Panel, RowList, Section } from "@/components/dashboard/page"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { Textarea } from "@/components/ui/textarea"
import { toast } from "sonner"
import { Brain, Copy, Loader2, Plus, Trash2 } from "lucide-react"

export default function MemoryPage() {
  const { isGuest, requireAuth } = useGuest()
  const [allMemories, setAllMemories] = useRemembered<Memory[]>("memories", [])
  const [search, setSearch] = useState("")
  const [newMemory, setNewMemory] = useState("")
  const [isSubmitting, setIsSubmitting] = useState(false)
  const [isSearchingSemantic, setIsSearchingSemantic] = useState(false)
  const [semanticExtraResults, setSemanticExtraResults] = useState<Memory[]>([])
  const searched = useRef<string | null>(null)
  const [pageLoading, setPageLoading] = useState(() => !recall("memories"))
  const [failed, setFailed] = useState(false)

  const starterTemplates = [
    "I prefer 30-minute meetings over 1-hour meetings whenever possible.",
    "Always format email summaries with bullet points and action items at the top.",
    "My primary working hours are 9:30 AM to 6:30 PM. Flag meetings outside this window.",
    "Do not schedule meetings on Friday afternoons reserved for deep work.",
  ]

  const loadMemories = useCallback(async () => {
    try {
      const res = await api.getMemories()
      setFailed(!res.ok)
      if (res.ok) setAllMemories((await res.json()).memories || [])
    } catch {
      setFailed(true)
    } finally {
      setPageLoading(false)
    }
  }, [setAllMemories])

  useEffect(() => {
    if (isGuest) setPageLoading(false)
    else loadMemories()
  }, [isGuest, loadMemories])

  // Match as the user types
  const displayedMemories = useMemo(() => {
    const query = search.trim().toLowerCase()
    if (!query) return allMemories

    const localMatches = allMemories.filter((m) => {
      const text = (m.memory || m.text || "").toLowerCase()
      return text.includes(query)
    })

    // Merge any additional matches discovered by semantic search
    if (semanticExtraResults.length > 0) {
      const localIds = new Set(localMatches.map((m) => m.id))
      const extra = semanticExtraResults.filter((m) => !localIds.has(m.id))
      return [...localMatches, ...extra]
    }

    return localMatches
  }, [allMemories, search, semanticExtraResults])

  // Search by meaning (button or Enter)
  const handleSemanticSearch = async () => {
    if (isGuest) {
      requireAuth(undefined, {
        title: "Sign in to search",
        action: "search Kai’s memory",
      })
      return
    }

    const query = search.trim()
    if (!query) {
      setSemanticExtraResults([])
      return
    }

    setIsSearchingSemantic(true)
    searched.current = query
    try {
      const res = await api.searchMemories(query)
      if (searched.current !== query) return // the search has changed since
      if (res.ok) {
        const data = await res.json()
        const remoteResults: Memory[] = data.memories || []
        setSemanticExtraResults(remoteResults)
        toast.info(remoteResults.length ? `Found ${remoteResults.length} related ${remoteResults.length === 1 ? "memory" : "memories"}` : "No related memories found")
      } else toast.error(await errorText(res))
    } catch {
      toast.error(NETWORK_ERROR)
    } finally {
      setIsSearchingSemantic(false)
    }
  }

  // Show the memory right away, take it back if saving fails
  const handleAddMemory = async (contentToAdd?: string) => {
    if (isGuest) {
      requireAuth(undefined, {
        title: "Sign in to add memories",
        action: "save things for Kai to remember",
      })
      return
    }

    const text = (contentToAdd || newMemory).trim()
    if (!text) return

    const tempId = `temp-${Date.now()}`
    const optimisticMemory: Memory = {
      id: tempId,
      memory: text,
      text: text,
      created_at: new Date().toISOString()
    }

    // 1. Immediately reflect in UI
    setAllMemories((prev) => [optimisticMemory, ...prev])
    setNewMemory("")

    // 2. Persist in background
    setIsSubmitting(true)
    try {
      const res = await api.addMemory(text)
      if (res.ok) {
        toast.success("Memory saved")
        const data = await res.json()
        const realId = data?.result?.results?.[0]?.id || data?.result?.id
        if (realId) {
          setAllMemories((prev) =>
            prev.map((m) => (m.id === tempId ? { ...m, id: realId } : m))
          )
        } else {
          // Still being saved: keep it on screen, then swap in the stored copy once it is listed
          for (let i = 0; i < 5; i++) {
            await new Promise((done) => setTimeout(done, 2000))
            const list = await api.getMemories().catch(() => null)
            const saved: Memory[] = list?.ok ? (await list.json()).memories || [] : []
            if (saved.some((m) => (m.memory || m.text) === text)) {
              setAllMemories((prev) => [...prev.filter((m) => m.id.startsWith("temp-") && m.id !== tempId), ...saved])
              break
            }
          }
        }
      } else {
        // Rollback on failure
        setAllMemories((prev) => prev.filter((m) => m.id !== tempId))
        toast.error(await errorText(res))
      }
    } catch {
      setAllMemories((prev) => prev.filter((m) => m.id !== tempId))
      toast.error(NETWORK_ERROR)
    } finally {
      setIsSubmitting(false)
    }
  }

  // Remove it right away, put it back if deleting fails
  const handleDeleteMemory = async (id: string) => {
    if (isGuest) {
      requireAuth(undefined, {
        title: "Sign in to continue",
        action: "delete memories",
      })
      return
    }

    const itemToDelete = [...allMemories, ...semanticExtraResults].find((m) => m.id === id)
    setAllMemories((prev) => prev.filter((m) => m.id !== id))
    setSemanticExtraResults((prev) => prev.filter((m) => m.id !== id))

    try {
      const res = await api.deleteMemory(id)
      if (res.ok) toast.success("Memory deleted")
      else if (itemToDelete) {
        setAllMemories((prev) => [itemToDelete, ...prev])
        toast.error("The memory couldn’t be deleted. Try again.")
      }
    } catch {
      if (itemToDelete) {
        setAllMemories((prev) => [itemToDelete, ...prev])
      }
      toast.error(NETWORK_ERROR)
    }
  }

  // Clear all memories
  const handleClearAll = async () => {
    if (isGuest) {
      requireAuth(undefined, {
        title: "Sign in to continue",
        action: "clear Kai’s memory",
      })
      return
    }

    const backup = [...allMemories]
    setAllMemories([])
    setSemanticExtraResults([])

    try {
      const res = await api.clearMemories()
      if (res.ok) toast.success("All memories deleted")
      else {
        setAllMemories(backup)
        toast.error("Your memories couldn’t be cleared. Try again.")
      }
    } catch {
      setAllMemories(backup)
      toast.error(NETWORK_ERROR)
    }
  }

  const copyText = (text: string) => {
    navigator.clipboard.writeText(text)
    toast.success("Copied")
  }

  if (pageLoading) return <Loading label="Loading memories" />

  const searching = !!search.trim()

  return (
    <div className="max-w-3xl space-y-10">
      <PageHeader title="Memory" description="Facts and preferences about you. Kai picks these up from your chats, and you can add your own." />

      <Panel className="space-y-5">
        <div className="space-y-1.5">
          <Label htmlFor="new-memory">Something Kai should remember</Label>
          <Textarea
            id="new-memory" rows={3} value={newMemory}
            placeholder="My manager is Sarah Chen. I take lunch from 1 PM to 2 PM."
            onChange={(e) => setNewMemory(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) handleAddMemory()
            }}
          />
        </div>
        <Button onClick={() => handleAddMemory()} disabled={!newMemory.trim() || isSubmitting}>
          {isSubmitting && <Loader2 className="animate-spin" />} Save memory
        </Button>
        <div className="border-t pt-4">
          <p className="text-muted-foreground text-sm">Or start with one of these. Selecting it saves it.</p>
          <ul className="mt-2">
            {starterTemplates.map((template) => (
              <li key={template}>
                <button type="button" onClick={() => handleAddMemory(template)}
                  className="hover:bg-muted -mx-2 flex w-full items-start gap-2 rounded-md px-2 py-1.5 text-left text-sm">
                  <Plus aria-hidden="true" className="text-primary mt-0.5 size-4 shrink-0" /> {template}
                </button>
              </li>
            ))}
          </ul>
        </div>
      </Panel>

      <Section
        title="Saved memories"
        description={searching ? `${displayedMemories.length} of ${allMemories.length} match your search.` : undefined}
        actions={allMemories.length > 0 && (
          <ConfirmDialog
            trigger={<Button variant="ghost" size="sm">Delete all</Button>}
            title="Delete all memories?" description="Kai forgets every saved fact and preference. This can’t be undone."
            confirmLabel="Delete all memories" onConfirm={handleClearAll} />
        )}
      >
        <div className="flex gap-2">
          <Input type="search" aria-label="Search memories" placeholder="Search memories" value={search}
            onChange={(e) => { setSearch(e.target.value); searched.current = null; setSemanticExtraResults([]) }}
            onKeyDown={(e) => e.key === "Enter" && handleSemanticSearch()} />
          <Button variant="outline" onClick={handleSemanticSearch} disabled={isSearchingSemantic || !searching}>
            {isSearchingSemantic && <Loader2 className="animate-spin" />} Search by meaning
          </Button>
        </div>

        {failed ? (
          <ErrorState message="Your memories couldn’t be loaded." onRetry={loadMemories} />
        ) : displayedMemories.length === 0 ? (
          <EmptyState icon={Brain} title={searching ? "No matches" : "No memories yet"}
            action={searching && <Button variant="outline" size="sm" onClick={() => { setSearch(""); setSemanticExtraResults([]) }}>Clear search</Button>}>
            {searching ? "Try another word, or search by meaning." : "Kai learns as you chat, or add something above."}
          </EmptyState>
        ) : (
          <RowList>
            {displayedMemories.map((m) => {
              const text = m.memory || m.text || ""
              const saving = m.id.startsWith("temp-")
              return (
                <li key={m.id} className="anim-row flex items-start gap-3 p-4">
                  <div className="min-w-0 flex-1 space-y-1">
                    <p className="text-[0.9375rem] leading-relaxed break-words">{text}</p>
                    <p className="text-muted-foreground text-sm">
                      {saving && isSubmitting ? "Saving…" : m.created_at
                        ? `Saved ${new Date(m.created_at).toLocaleDateString(undefined, { month: "short", day: "numeric", year: "numeric" })}`
                        : "Saved"}
                    </p>
                  </div>
                  <Button variant="ghost" size="icon-sm" aria-label="Copy this memory" onClick={() => copyText(text)}><Copy /></Button>
                  <Button variant="ghost" size="icon-sm" aria-label="Delete this memory" disabled={saving} onClick={() => handleDeleteMemory(m.id)}><Trash2 /></Button>
                </li>
              )
            })}
          </RowList>
        )}
      </Section>
    </div>
  )
}
