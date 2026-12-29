"use client"

import * as React from "react"

/** Holds back the anim-* effects of its children until they scroll into view, once. */
export function Reveal({ as = "div", ...props }: { as?: "div" | "ul" | "ol" | "li" | "section" } & React.HTMLAttributes<HTMLElement>) {
  const Tag = as as "div" // every allowed tag takes the same props
  const ref = React.useRef<HTMLDivElement>(null)
  React.useEffect(() => {
    const el = ref.current
    if (!el || el.getBoundingClientRect().top < window.innerHeight * 0.85) return
    if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) return
    el.dataset.reveal = "waiting"
    const watch = new IntersectionObserver(([entry]) => {
      if (!entry.isIntersecting) return
      delete el.dataset.reveal
      watch.disconnect()
    }, { rootMargin: "0px 0px -18% 0px" })
    watch.observe(el)
    return () => {
      delete el.dataset.reveal
      watch.disconnect()
    }
  }, [])
  return <Tag {...props} ref={ref} />
}

/** Counts up to a number when it first appears. Screen readers get the final value. */
export function CountUp({ value, className }: { value: number; className?: string }) {
  const [shown, setShown] = React.useState(value)
  React.useEffect(() => {
    if (!value || window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
      setShown(value)
      return
    }
    const start = performance.now()
    let frame = requestAnimationFrame(function step(now: number) {
      const t = Math.min(1, Math.max(0, (now - start) / 800))
      setShown(Math.round(value * (1 - (1 - t) ** 3)))
      if (t < 1) frame = requestAnimationFrame(step)
    })
    return () => cancelAnimationFrame(frame)
  }, [value])
  return <span className={className}><span aria-hidden="true">{shown}</span><span className="sr-only">{value}</span></span>
}
