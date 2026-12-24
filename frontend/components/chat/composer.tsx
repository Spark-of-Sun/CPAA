"use client"

import { useEffect, useRef } from "react"
import { ArrowUp, Loader2, Square } from "lucide-react"
import { Button } from "@/components/ui/button"

export const MAX_LENGTH = 4000

export function Composer({ value, onChange, onSend, onStop, stopping, busy, focusKey }: {
  value: string; onChange: (v: string) => void; onSend: () => void
  /** Given while Kai is replying: Send becomes Stop */
  onStop?: () => void; stopping?: boolean; busy: boolean; focusKey: string | null
}) {
  const box = useRef<HTMLTextAreaElement>(null)

  useEffect(() => { // grows with the text, up to a limit
    const el = box.current
    if (!el) return
    el.style.height = "auto"
    el.style.height = `${Math.min(el.scrollHeight, 200)}px`
  }, [value])

  useEffect(() => { // not on phones, where it would open the keyboard
    if (window.matchMedia("(hover: hover)").matches) box.current?.focus()
  }, [focusKey])

  return (
    <form onSubmit={(e) => { e.preventDefault(); onSend() }}
      className="bg-card border-input focus-within:border-ring focus-within:ring-ring/25 flex items-end gap-2 rounded-2xl border p-2 shadow-sm transition-shadow focus-within:ring-[3px]">
      <textarea ref={box} rows={1} value={value} maxLength={MAX_LENGTH} onChange={(e) => onChange(e.target.value)}
        onKeyDown={(e) => {
          if (e.key !== "Enter" || e.shiftKey || e.nativeEvent.isComposing) return
          e.preventDefault()
          onSend()
        }}
        aria-label="Message Kai" placeholder="Message Kai"
        className="placeholder:text-muted-foreground max-h-[200px] flex-1 resize-none bg-transparent px-2 py-1.5 leading-relaxed outline-none" />
      {onStop ? (
        <Button type="button" size="icon" aria-label={stopping ? "Stopping" : "Stop Kai"} title={stopping ? "Stopping" : "Stop"} disabled={stopping} onClick={onStop} className="rounded-xl">
          {stopping ? <Loader2 className="animate-spin" /> : <Square className="size-3.5 fill-current" />}
        </Button>
      ) : (
        <Button type="submit" size="icon" aria-label="Send" disabled={busy || !value.trim()} className="rounded-xl"><ArrowUp /></Button>
      )}
    </form>
  )
}
