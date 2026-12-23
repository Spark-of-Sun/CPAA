import type { Metadata } from "next"
import Link from "next/link"
import { Points, SitePage, SplitSection } from "@/components/site/site-page"
import { Button } from "@/components/ui/button"

export const metadata: Metadata = { title: "Titan, the engine behind Kai" }

const PARTS = [
  { title: "Only the tools a request needs", text: "Simple requests go to one agent, which keeps them quick. Requests that span email, calendar and tasks go to a team of specialists." },
  { title: "Checks calendars before booking", text: "If there is a clash, Kai suggests other times instead of booking over it." },
  { title: "Remembers the conversation", text: "The last 10 messages stay in view, and older history can be searched." },
  { title: "Finds tasks for you", text: "Deadlines and requests in emails and messages are picked out and added to your list." },
]
const NUMBERS = [
  ["15 minutes", "Default time between rating new emails and messages"],
  ["10 messages", "Kept in view during a conversation"],
  ["100 a minute", "Request limit for each user"],
  ["60 seconds", "How long repeated look-ups are reused"],
]

export default function TitanPage() {
  return (
    <SitePage title="Titan, the engine behind Kai" lead="Titan decides which integrations a request needs, keeps track of the conversation, and holds anything risky until you approve it.">
      <SplitSection title="What it does"><Points columns items={PARTS} /></SplitSection>
      <SplitSection title="By the numbers">
        <dl className="divide-y [&>*:first-child]:pt-0">
          {NUMBERS.map(([value, text]) => (
            <div key={value} className="grid gap-x-8 gap-y-1 py-5 sm:grid-cols-[11rem_1fr] sm:items-baseline">
              <dt className="text-xl font-bold tracking-tight">{value}</dt><dd className="text-muted-foreground">{text}</dd>
            </div>
          ))}
        </dl>
      </SplitSection>
      <div className="flex flex-wrap gap-3">
        <Button asChild size="lg"><Link href="/request-access">Request access</Link></Button>
        <Button asChild size="lg" variant="outline"><Link href="/docs">Read the docs</Link></Button>
      </div>
    </SitePage>
  )
}
