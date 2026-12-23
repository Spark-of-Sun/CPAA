import { MarketingNavbar } from "@/components/marketing-navbar"
import { MarketingFooter } from "@/components/marketing-footer"
import { HealthList } from "@/components/health-list"

export default function StatusPage() {
  return (
    <div className="min-h-screen flex flex-col bg-background text-foreground bg-grid-pattern relative">
      <MarketingNavbar />
      <main className="flex-1 w-full py-16 md:py-24 max-w-3xl mx-auto px-4 sm:px-6 lg:px-8 space-y-8">
        <div className="space-y-2">
          <h1 className="text-3xl font-extrabold tracking-tight">Service status</h1>
          <p className="text-sm text-muted-foreground">
            Checked live from this page and refreshed every minute. We don&apos;t publish uptime history yet.
          </p>
        </div>
        <div className="glass-card rounded-2xl border border-border px-6 py-3">
          <HealthList />
        </div>
        <p className="text-xs text-muted-foreground">
          WhatsApp, Composio and the AI model provider run on their own services and aren&apos;t covered by this check.
        </p>
      </main>
      <MarketingFooter />
    </div>
  )
}
