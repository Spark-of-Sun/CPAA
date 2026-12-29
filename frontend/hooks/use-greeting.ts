import { useSyncExternalStore } from "react"

/** From this hour on. Each period has a few greetings, and the day decides which one is shown. */
const PERIODS: [from: number, greetings: string[]][] = [
  [0, ["Burning the midnight oil", "In the still of the night", "A nocturnal welcome"]],
  [4, ["Up before the sun", "Greetings at first light", "A serene dawn to you"]],
  [6, ["A radiant morning to you", "Rise and flourish", "A splendid morning to you"]],
  [9, ["A productive morning to you", "The morning is in full stride", "Onward and upward"]],
  [12, ["A pleasant midday to you", "Greetings at high noon", "The day is at its zenith"]],
  [14, ["A fruitful afternoon to you", "A gracious afternoon to you", "The afternoon is in full swing"]],
  [17, ["A golden hour welcome", "Greetings as the day mellows", "A resplendent sunset to you"]],
  [19, ["A tranquil evening to you", "A most pleasant evening", "Time to unwind"]],
  [22, ["A peaceful night to you", "The day draws to a close", "A restful night to you"]],
]

export function greetingAt(now: Date) {
  const [, greetings] = PERIODS.findLast(([from]) => now.getHours() >= from)!
  return greetings[now.getDate() % greetings.length]
}

const everyMinute = (update: () => void) => {
  const timer = setInterval(update, 60_000)
  return () => clearInterval(timer)
}

/** A greeting for the visitor's own time of day. It changes by itself while the page is open. */
export const useGreeting = () => useSyncExternalStore(everyMinute, () => greetingAt(new Date()), () => "Welcome")
