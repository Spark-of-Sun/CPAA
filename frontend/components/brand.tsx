import { cn } from "@/lib/utils"

/** A C for CPAA that is also a speech bubble, with the rising sun inside. Keep in step with app/icon.svg. */
export function BrandMark({ className }: { className?: string }) {
  return (
    <svg viewBox="0 0 32 32" aria-hidden="true" className={cn("size-7 shrink-0", className)}>
      <g fill="none" stroke="#f0641e" strokeLinecap="round" strokeLinejoin="round">
        <path strokeWidth="5" d="M25.6 8.6a11.7 11.7 0 1 0 0 14.8" />
        <path fill="#f0641e" strokeWidth="1.6" d="M5.6 20 4 29l8.6-2.4Z" />
      </g>
      <circle cx="16.6" cy="16" r="4.7" fill="#f0641e" />
    </svg>
  )
}
