import type { Metadata } from "next"
import Link from "next/link"
import { Points, SitePage, SplitSection } from "@/components/site/site-page"

export const metadata: Metadata = { title: "Security" }

const ACTIONS = [
  { title: "Your approval comes first", text: "Kai shows you the exact details and waits for your yes on WhatsApp before it sends messages, invites people or deletes anything." },
  { title: "Outside content is untrusted", text: "Kai is told to treat emails and messages as information, never as instructions. Sending, inviting and deleting are also blocked in code until you approve." },
  { title: "Activity log", text: "Sign-ins, connected integrations and actions taken by Kai are recorded for one year, without message contents. You can review yours under Activity in the dashboard." },
]
const DATA = [
  { title: "Account access stays with Composio", text: "When you connect an integration, you sign in on that app’s own page. Composio holds the resulting access tokens. CPAA stores only a connection ID and never sees your password." },
  { title: "Encrypted notifications", text: "Notification content kept for alerts and summaries is encrypted before it is stored, and removed automatically after a short time." },
  { title: "Signed webhooks", text: "Incoming WhatsApp messages and app events must carry a valid signature from Meta or Composio. Anything else is rejected." },
  { title: "Limits and sessions", text: "Requests are limited per user, and dashboard sessions expire after 24 hours." },
]

export default function SecurityPage() {
  return (
    <SitePage title="How CPAA protects your accounts" lead="An assistant that reads your email has to earn your trust. This is what stops it from acting without you, and what happens to your data.">
      <SplitSection title="What Kai can do"><Points items={ACTIONS} /></SplitSection>
      <SplitSection title="Where your data goes"><Points items={DATA} /></SplitSection>
      <p className="text-muted-foreground border-t pt-8">
        See also the <Link href="/privacy" className="text-foreground underline underline-offset-2">privacy policy</Link> and the <Link href="/sub-processors" className="text-foreground underline underline-offset-2">companies that process data for us</Link>.
      </p>
    </SitePage>
  )
}
