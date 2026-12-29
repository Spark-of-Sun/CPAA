"use client"

import Link from "next/link"
import { api } from "@/lib/api"
import { useSignedIn } from "@/hooks/use-signed-in"
import { Button } from "@/components/ui/button"

export function StartButtons({ onColour = false }: { onColour?: boolean }) {
  const signedIn = useSignedIn()
  if (signedIn) return <Button asChild size="lg" variant={onColour ? "highlight" : "default"}><Link href="/dashboard">Open dashboard</Link></Button>
  return (
    <div className="flex flex-wrap gap-3">
      <Button asChild size="lg" variant={onColour ? "highlight" : "default"}><a href={api.login()}>Get started</a></Button>
      <Button asChild size="lg" variant="outline" className={onColour ? "border-white/50 bg-transparent text-white hover:bg-white/15 hover:text-white dark:bg-transparent" : undefined}><Link href="/dashboard">Look around as a guest</Link></Button>
    </div>
  )
}
