"use client"

import { useEffect, useRef, useState } from "react"
import { RotateCcw } from "lucide-react"
import { Status, type Tone } from "@/components/dashboard/page"
import { ToolLogo } from "@/components/tool-logo"
import { cn } from "@/lib/utils"

/** In ranked order; `arrived` is the order they came in. */
const ITEMS: { app: string; text: string; level: string; tone: Tone; result: string; arrived: number }[] = [
  { app: "gmail", text: "Client says the site is down", level: "High", tone: "strong", result: "On WhatsApp now", arrived: 2 },
  { app: "slack", text: "Draft contract ready to read", level: "Medium", tone: "attention", result: "Next time you chat", arrived: 3 },
  { app: "googlecalendar", text: "Friday stand-up moved to 10", level: "Medium", tone: "attention", result: "Next time you chat", arrived: 0 },
  { app: "gmail", text: "Your weekly newsletter", level: "Low", tone: "info", result: "In the daily summary", arrived: 1 },
]
const ROW = 76

/** New messages arrive in any order, then sort themselves by what matters. */
export function TriageDemo() {
  const [sorted, setSorted] = useState(true) // the finished list is what shows without JavaScript or motion
  const box = useRef<HTMLDivElement>(null)
  const timer = useRef<ReturnType<typeof setTimeout>>(undefined)

  const play = () => {
    clearTimeout(timer.current)
    setSorted(false)
    timer.current = setTimeout(() => setSorted(true), 1500)
  }

  useEffect(() => {
    if (window.matchMedia("(prefers-reduced-motion: reduce)").matches || !box.current) return
    const start = requestAnimationFrame(() => setSorted(false))
    const watch = new IntersectionObserver(([entry]) => {
      if (!entry.isIntersecting) return
      watch.disconnect()
      timer.current = setTimeout(() => setSorted(true), 1100)
    }, { threshold: 0.6 })
    watch.observe(box.current)
    return () => {
      cancelAnimationFrame(start)
      watch.disconnect()
      clearTimeout(timer.current)
    }
  }, [])

  return (
    <div ref={box}>
      <ul className="relative" style={{ height: ITEMS.length * ROW }}>
        {ITEMS.map((item, i) => (
          <li key={item.text}
            style={{ transform: `translateY(${(sorted ? i : item.arrived) * ROW}px)`, transitionDelay: sorted ? `${i * 90}ms` : "0ms" }}
            className={cn("bg-card absolute inset-x-0 top-0 flex h-[66px] items-center gap-3 rounded-xl border-l-4 px-4 shadow-md shadow-black/10 transition-[transform,border-color] duration-700 ease-[cubic-bezier(0.3,1.2,0.4,1)]",
              !sorted ? "border-l-border" : item.tone === "strong" ? "border-l-highlight" : item.tone === "attention" ? "border-l-foreground" : "border-l-input")}>
            <span className="flex size-9 shrink-0 items-center justify-center rounded-lg bg-white ring-1 ring-black/10"><ToolLogo name={item.app} alt="" size="sm" /></span>
            <span className="min-w-0 flex-1">
              <span className="block truncate font-medium">{item.text}</span>
              <span className="text-muted-foreground block text-sm">{sorted ? item.result : "Just arrived"}</span>
            </span>
            <span className={cn("transition duration-300", sorted ? "scale-100 opacity-100" : "scale-50 opacity-0")}><Status tone={item.tone}>{item.level}</Status></span>
          </li>
        ))}
      </ul>
      <button type="button" onClick={play} className="text-primary mt-1 inline-flex items-center gap-1.5 rounded-md py-1.5 text-sm font-semibold hover:underline">
        <RotateCcw aria-hidden="true" className="size-4" /> Sort again
      </button>
    </div>
  )
}
