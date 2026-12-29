import type { CSSProperties } from "react"
import { POPULAR_APPS, type PopularApp } from "@/lib/popular-apps"
import { cn } from "@/lib/utils"

function Row({ apps, seconds, reverse }: { apps: PopularApp[]; seconds: number; reverse?: boolean }) {
  const tiles = (copy: boolean) => (
    <ul aria-hidden={copy} className="flex shrink-0 gap-4 pr-4">
      {apps.map((a) => (
        <li key={a.slug} className="flex items-center gap-3 rounded-2xl border bg-white py-3 pr-5 pl-3 text-[#0a0a0a] shadow-sm shadow-black/5 transition duration-300 hover:-translate-y-1 hover:border-[#f0641e] hover:shadow-lg">
          {/* eslint-disable-next-line @next/next/no-img-element */}
          <img src={a.logo} alt="" loading="lazy" className="size-9 object-contain" />
          <span className="font-medium whitespace-nowrap">{a.name}</span>
        </li>
      ))}
    </ul>
  )
  return (
    <div className={cn("app-row flex w-max", reverse && "app-row-reverse")} style={{ "--t": `${seconds}s` } as CSSProperties}>
      {tiles(false)}
      {tiles(true)}
    </div>
  )
}

/** Three rows of apps drifting past each other. Pauses under the pointer; stands still with reduced motion. */
export function AppWall() {
  const third = Math.ceil(POPULAR_APPS.length / 3)
  return (
    <div className="app-wall space-y-4 overflow-hidden py-2">
      <Row apps={POPULAR_APPS.slice(0, third)} seconds={70} />
      <Row apps={POPULAR_APPS.slice(third, third * 2)} seconds={85} reverse />
      <Row apps={POPULAR_APPS.slice(third * 2)} seconds={75} />
    </div>
  )
}
