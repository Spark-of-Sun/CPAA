import type { Metadata } from "next"
import { HealthList } from "@/components/health-list"
import { SitePage } from "@/components/site/site-page"

export const metadata: Metadata = { title: "Status" }

export default function StatusPage() {
  return (
    <SitePage title="Service status" lead="Checked live from this page and refreshed every minute. We don’t publish uptime history yet.">
      <div className="max-w-2xl">
        <div className="bg-card rounded-xl border px-5 py-1"><HealthList /></div>
        <p className="text-muted-foreground mt-4 text-sm">WhatsApp, Composio and the AI model provider run on their own services and aren’t covered by this check.</p>
      </div>
    </SitePage>
  )
}
