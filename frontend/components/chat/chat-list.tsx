"use client"

import { useState } from "react"
import { MoreHorizontal, Pencil, Plus, Trash2 } from "lucide-react"
import { WebChat } from "@/lib/api"
import { cn } from "@/lib/utils"
import {
  AlertDialog, AlertDialogAction, AlertDialogCancel, AlertDialogContent, AlertDialogDescription, AlertDialogFooter, AlertDialogHeader, AlertDialogTitle,
} from "@/components/ui/alert-dialog"
import { Button } from "@/components/ui/button"
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuTrigger } from "@/components/ui/dropdown-menu"
import { Input } from "@/components/ui/input"

const DAY = 86_400_000

function groupOf(updated: string) {
  const midnight = new Date().setHours(0, 0, 0, 0)
  const t = new Date(updated).getTime()
  return t >= midnight ? "Today" : t >= midnight - DAY ? "Yesterday" : t >= midnight - 7 * DAY ? "Last 7 days" : "Older"
}

export function ChatList({ chats, current, onOpen, onNew, onRename, onDelete }: {
  chats: WebChat[]; current: string | null; onOpen: (id: string) => void; onNew: () => void
  onRename: (id: string, title: string) => void; onDelete: (id: string) => void
}) {
  const [editing, setEditing] = useState<string | null>(null)
  const [deleting, setDeleting] = useState<WebChat | null>(null)

  const save = (chat: WebChat, title: string) => {
    setEditing(null)
    if (title.trim() && title.trim() !== chat.title) onRename(chat.id, title.trim())
  }

  return (
    <div className="flex h-full flex-col">
      <div className="p-3">
        <Button variant="outline" className="w-full justify-start" onClick={onNew}><Plus /> New chat</Button>
      </div>
      <nav aria-label="Your chats" className="min-h-0 flex-1 overflow-y-auto px-3 pb-3">
        {chats.length === 0 && <p className="text-muted-foreground px-2 py-1 text-sm">Your chats will be listed here.</p>}
        {["Today", "Yesterday", "Last 7 days", "Older"].map((group) => {
          const rows = chats.filter((c) => groupOf(c.updated_at) === group)
          return rows.length > 0 && (
            <section key={group} className="mb-4">
              <h2 className="text-muted-foreground px-2 pb-1 text-xs font-semibold">{group}</h2>
              <ul className="space-y-0.5">
                {rows.map((c) => (
                  <li key={c.id} className={cn("group/row hover:bg-accent flex items-center rounded-md", c.id === current && "bg-accent")}>
                    {editing === c.id ? (
                      <Input autoFocus defaultValue={c.title} maxLength={100} aria-label="Chat name" className="h-8"
                        onFocus={(e) => e.target.select()} onBlur={(e) => save(c, e.target.value)}
                        onKeyDown={(e) => {
                          if (e.key === "Enter" && !e.nativeEvent.isComposing) e.currentTarget.blur()
                          if (e.key === "Escape") { e.currentTarget.value = c.title; e.currentTarget.blur() }
                        }} />
                    ) : (
                      <>
                        <button type="button" onClick={() => onOpen(c.id)} aria-current={c.id === current ? "page" : undefined} title={c.title}
                          className={cn("min-w-0 flex-1 truncate rounded-md px-2 py-1.5 text-left text-sm focus-visible:-outline-offset-2", c.id === current && "font-semibold")}>
                          {c.title}
                        </button>
                        <DropdownMenu>
                          <DropdownMenuTrigger aria-label={`Options for ${c.title}`}
                            className="text-muted-foreground hover:text-foreground mr-1 rounded p-1 focus-visible:opacity-100 data-[state=open]:opacity-100 lg:opacity-0 lg:group-hover/row:opacity-100">
                            <MoreHorizontal className="size-4" />
                          </DropdownMenuTrigger>
                          {/* Without this the menu takes the focus back from the name field */}
                          <DropdownMenuContent align="end" onCloseAutoFocus={(e) => e.preventDefault()}>
                            <DropdownMenuItem onSelect={() => setEditing(c.id)}><Pencil /> Rename</DropdownMenuItem>
                            <DropdownMenuItem variant="destructive" onSelect={() => setDeleting(c)}><Trash2 /> Delete</DropdownMenuItem>
                          </DropdownMenuContent>
                        </DropdownMenu>
                      </>
                    )}
                  </li>
                ))}
              </ul>
            </section>
          )
        })}
      </nav>

      <AlertDialog open={!!deleting} onOpenChange={(open) => !open && setDeleting(null)}>
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>Delete this chat?</AlertDialogTitle>
            <AlertDialogDescription>“{deleting?.title}” and its messages are deleted. Memories and tasks are kept. This can’t be undone.</AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel>Cancel</AlertDialogCancel>
            <AlertDialogAction className="bg-destructive text-destructive-foreground hover:bg-destructive/90" onClick={() => deleting && onDelete(deleting.id)}>Delete chat</AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </div>
  )
}
