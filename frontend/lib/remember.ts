"use client"

import { type Dispatch, type SetStateAction, useCallback, useEffect, useState } from "react"

/**
 * What the dashboard pages loaded, kept while the site stays open, so coming back to a page shows it at once.
 * Pages still load fresh data every time they open. Signing in or out reloads the site, which empties this.
 */
const kept = new Map<string, unknown>()

export const recall = <T>(key: string) => kept.get(key) as T | undefined
export const remember = (key: string, value: unknown) => { if (typeof window !== "undefined") kept.set(key, value) }

/** useState that starts with what was last kept under this name. The starting value itself is not kept. */
export function useRemembered<T>(key: string, initial: T): [T, Dispatch<SetStateAction<T>>] {
  const [value, setValue] = useState<T>(() => recall<T>(key) ?? initial)
  const [first] = useState(value)

  useEffect(() => { if (value !== first) remember(key, value) }, [key, value, first])

  const set = useCallback((next: SetStateAction<T>) => {
    if (typeof next !== "function") remember(key, next) // also when the page was left before the reply came
    setValue(next)
  }, [key])
  return [value, set]
}
