"use client"

import { useEffect, useState } from "react"
import { api, Health } from "@/lib/api"

const PARTS: { key: keyof Health["components"]; label: string }[] = [
  { key: "api", label: "Assistant API" },
  { key: "database", label: "Database" },
  { key: "redis", label: "Cache and alerts queue" },
]

/** Live result of /health/details. Shows only what was actually checked. */
export function HealthList() {
  const [health, setHealth] = useState<Health | null>(null)
  const [failed, setFailed] = useState(false)

  useEffect(() => {
    let active = true
    const check = async () => {
      try {
        const res = await api.getHealth()
        if (!res.ok) throw new Error()
        const data: Health = await res.json()
        if (active) {
          setHealth(data)
          setFailed(false)
        }
      } catch {
        if (active) setFailed(true)
      }
    }
    check()
    const timer = setInterval(check, 60_000)
    return () => {
      active = false
      clearInterval(timer)
    }
  }, [])

  return (
    <div className="divide-y divide-border/60 text-xs" aria-live="polite">
      {PARTS.map(({ key, label }) => {
        const state = failed ? "down" : health?.components[key]
        return (
          <div key={key} className="flex items-center justify-between py-2.5">
            <span className="text-foreground">{label}</span>
            <span
              className={`flex items-center gap-1.5 font-medium ${
                state === "up"
                  ? "text-emerald-600 dark:text-emerald-400"
                  : state === "down"
                    ? "text-red-600 dark:text-red-400"
                    : "text-muted-foreground"
              }`}
            >
              <span className="size-1.5 rounded-full bg-current" />
              {state === "up" ? "Working" : state === "down" ? "Not reachable" : "Checking…"}
            </span>
          </div>
        )
      })}
    </div>
  )
}
