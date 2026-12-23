"use client"

import * as React from "react"
import { Loader2, type LucideIcon } from "lucide-react"
import { cn } from "@/lib/utils"
import { Button } from "@/components/ui/button"
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
  AlertDialogTrigger,
} from "@/components/ui/alert-dialog"

export function PageHeader({ title, description, actions }: { title: string; description?: React.ReactNode; actions?: React.ReactNode }) {
  return (
    <header className="flex flex-col gap-4 sm:flex-row sm:items-start sm:justify-between">
      <div className="min-w-0">
        <h1 className="text-2xl font-bold tracking-tight">{title}</h1>
        {description && <p className="text-muted-foreground mt-1.5 max-w-prose text-[0.9375rem] leading-relaxed text-pretty">{description}</p>}
      </div>
      {actions && <div className="flex shrink-0 flex-wrap items-center gap-2">{actions}</div>}
    </header>
  )
}

export function Section({ title, description, actions, children, className }: {
  title: string; description?: React.ReactNode; actions?: React.ReactNode; children: React.ReactNode; className?: string
}) {
  return (
    <section className={cn("space-y-4", className)}>
      <div className="flex flex-wrap items-end justify-between gap-x-4 gap-y-2">
        <div>
          <h2 className="text-lg font-semibold tracking-tight">{title}</h2>
          {description && <p className="text-muted-foreground mt-0.5 max-w-prose text-sm leading-relaxed">{description}</p>}
        </div>
        {actions}
      </div>
      {children}
    </section>
  )
}

export function Panel({ className, ...props }: React.ComponentProps<"div">) {
  return <div className={cn("bg-card rounded-xl border p-5", className)} {...props} />
}

/** Rows in one bordered block. Use with <li>. */
export function RowList({ className, ...props }: React.ComponentProps<"ul">) {
  return <ul className={cn("bg-card divide-y overflow-hidden rounded-xl border", className)} {...props} />
}

const TONES = {
  success: "bg-success text-success-foreground",
  attention: "bg-attention text-attention-foreground",
  danger: "bg-danger text-danger-foreground",
  strong: "bg-primary fill-sun text-primary-foreground",
  info: "bg-success text-success-foreground ring-1 ring-inset ring-border",
  neutral: "bg-secondary text-muted-foreground",
}
export type Tone = keyof typeof TONES

export function Status({ tone = "neutral", className, children }: { tone?: Tone; className?: string; children: React.ReactNode }) {
  return (
    <span className={cn("inline-flex shrink-0 items-center rounded px-2 py-0.5 text-xs font-semibold", TONES[tone], className)}>
      {children}
    </span>
  )
}

export function Notice({ title, children, action }: { title: string; children: React.ReactNode; action?: React.ReactNode }) {
  return (
    <div className="border-attention-border bg-attention text-attention-foreground flex flex-col gap-4 rounded-xl border p-5 sm:flex-row sm:items-center sm:justify-between">
      <div>
        <p className="font-semibold">{title}</p>
        <div className="mt-1 max-w-prose text-sm leading-relaxed">{children}</div>
      </div>
      {action && <div className="shrink-0">{action}</div>}
    </div>
  )
}

export function Loading({ label = "Loading" }: { label?: string }) {
  return (
    <div role="status" className="text-muted-foreground flex h-40 items-center justify-center gap-2 text-sm">
      <Loader2 aria-hidden="true" className="size-4 animate-spin" /> {label}…
    </div>
  )
}

export function ErrorState({ message, onRetry }: { message: string; onRetry: () => void }) {
  return (
    <div role="alert" className="bg-card flex flex-col items-start gap-3 rounded-xl border p-6 text-sm">
      <p>{message} Check your connection, then try again.</p>
      <Button variant="outline" size="sm" onClick={onRetry}>Try again</Button>
    </div>
  )
}

export function EmptyState({ icon: Icon, title, children, action }: { icon: LucideIcon; title: string; children?: React.ReactNode; action?: React.ReactNode }) {
  return (
    <div className="border-input flex flex-col items-center rounded-xl border border-dashed px-6 py-12 text-center">
      <span className="anim-pop bg-success text-success-foreground flex size-12 items-center justify-center rounded-2xl rounded-bl-sm"><Icon aria-hidden="true" className="size-6" /></span>
      <p className="mt-3 font-semibold">{title}</p>
      {children && <p className="text-muted-foreground mt-1 max-w-sm text-sm leading-relaxed">{children}</p>}
      {action && <div className="mt-4">{action}</div>}
    </div>
  )
}

/** Asks before doing something that can't be undone. */
export function ConfirmDialog({ trigger, title, description, confirmLabel, onConfirm }: {
  trigger: React.ReactNode; title: string; description: string; confirmLabel: string; onConfirm: () => void
}) {
  return (
    <AlertDialog>
      <AlertDialogTrigger asChild>{trigger}</AlertDialogTrigger>
      <AlertDialogContent>
        <AlertDialogHeader>
          <AlertDialogTitle>{title}</AlertDialogTitle>
          <AlertDialogDescription>{description}</AlertDialogDescription>
        </AlertDialogHeader>
        <AlertDialogFooter>
          <AlertDialogCancel>Cancel</AlertDialogCancel>
          <AlertDialogAction onClick={onConfirm} className="bg-destructive text-destructive-foreground hover:bg-destructive/90">
            {confirmLabel}
          </AlertDialogAction>
        </AlertDialogFooter>
      </AlertDialogContent>
    </AlertDialog>
  )
}

/** One choice out of a few, shown side by side. */
export function Segmented<T extends string>({ label, value, options, onChange, className }: {
  label: string; value?: T; options: { value: T; label: string }[]; onChange: (value: T) => void; className?: string
}) {
  const box = React.useRef<HTMLDivElement>(null)
  const labels = options.map((o) => o.label).join("|") // their width moves the highlight
  const [thumb, setThumb] = React.useState<{ left: number; width: number } | null>(null)
  React.useEffect(() => {
    const el = box.current
    if (!el) return
    const measure = () => {
      const on = el.querySelector<HTMLElement>('[aria-pressed="true"]')
      setThumb(on ? { left: on.offsetLeft, width: on.offsetWidth } : null)
    }
    measure()
    const watch = new ResizeObserver(measure)
    watch.observe(el)
    return () => watch.disconnect()
  }, [value, labels])

  return (
    <div ref={box} role="group" aria-label={label} className={cn("bg-secondary relative inline-flex max-w-full gap-0.5 overflow-x-auto rounded-lg p-0.5", className)}>
      {thumb && <span aria-hidden="true" className="bg-primary absolute inset-y-0.5 left-0 rounded-md transition-[transform,width] duration-300 ease-out" style={{ width: thumb.width, transform: `translateX(${thumb.left}px)` }} />}
      {options.map((o) => (
        <button
          key={o.value}
          type="button"
          aria-pressed={value === o.value}
          onClick={() => onChange(o.value)}
          className={cn(
            "relative h-8 shrink-0 rounded-md px-3 text-sm font-medium transition-colors duration-300 focus-visible:-outline-offset-2",
            value === o.value ? cn("text-primary-foreground", !thumb && "bg-primary") : "text-muted-foreground hover:text-foreground",
          )}
        >
          {o.label}
        </button>
      ))}
    </div>
  )
}
