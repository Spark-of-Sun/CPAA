import * as React from "react"
import { ChevronDown } from "lucide-react"
import { cn } from "@/lib/utils"

export function NativeSelect({ className, ...props }: React.ComponentProps<"select">) {
  return (
    <span className={cn("relative inline-block", className)}>
      <select
        className="border-input bg-card h-9 w-full appearance-none rounded-md border pr-9 pl-3 text-base outline-none focus-visible:border-ring focus-visible:ring-[3px] focus-visible:ring-ring/50 disabled:opacity-50 md:text-sm"
        {...props}
      />
      <ChevronDown aria-hidden="true" className="text-muted-foreground pointer-events-none absolute top-2.5 right-3 size-4" />
    </span>
  )
}
