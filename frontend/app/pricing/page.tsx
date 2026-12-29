import type { Metadata } from "next"
import Link from "next/link"
import { Points, SitePage, SplitSection } from "@/components/site/site-page"
import { StartButtons } from "@/components/site/start-buttons"

export const metadata: Metadata = { title: "Pricing" }

const PLANS = [
  { name: "Pro", price: "$20 a month, or $16 a month billed yearly", text: "For people who live in their inbox: more control over how often items are rated and how long they are kept." },
  { name: "Team", price: "$40 per person a month, or $32 billed yearly", text: "Scheduling across a team’s calendars, with shared billing and admin." },
  { name: "Enterprise", price: "Priced per contract", text: "Private deployment, company sign-in and a dedicated contact." },
]

const FAQ = [
  { title: "Do I need to install an app?", text: "No. You talk to Kai in WhatsApp and manage settings in your browser." },
  { title: "Do I need a card to start?", text: "No. There is no payment step today." },
  { title: "How are my email and calendar sign-ins protected?", text: "You sign in on each app’s own page. Composio, our integration provider, holds the access tokens, and we never see your password." },
]

export default function PricingPage() {
  return (
    <SitePage title="Free while we’re in the pilot" lead="There is nothing to pay today. The plans below are what we intend to offer later, and prices may change.">
      <section className="border-primary rounded-2xl border-2 p-6 sm:p-9">
        <h2 className="text-2xl font-bold tracking-tight">Starter</h2>
        <p className="mt-1 text-lg">$0</p>
        <ul className="mt-6 mb-8 grid list-disc gap-x-10 gap-y-2.5 pl-5 sm:grid-cols-2">
          <li>One linked WhatsApp number</li>
          <li>Gmail, Google Calendar, Slack and hundreds of other integrations</li>
          <li>Tasks and reminders</li>
          <li>Ranked alerts and a daily summary</li>
          <li>Memory, notes and searchable history</li>
          <li>Approval before anything is sent</li>
        </ul>
        <StartButtons />
        <p className="text-muted-foreground mt-4 text-sm">Your number needs to be on our pilot list. <Link href="/request-access" className="text-foreground underline underline-offset-2">Request access</Link></p>
      </section>

      <SplitSection title="Paid plans" lead="Planned for later. These can’t be bought yet.">
        <ul className="divide-y [&>*:first-child]:pt-0">
          {PLANS.map((p) => (
            <li key={p.name} className="py-6">
              <p className="text-lg font-semibold">{p.name}</p>
              <p className="mt-1">{p.price}</p>
              <p className="text-muted-foreground mt-1.5 max-w-prose leading-relaxed">{p.text}</p>
            </li>
          ))}
        </ul>
        <p className="text-muted-foreground mt-5">Interested in one of these? <Link href="/contact" className="text-foreground underline underline-offset-2">Tell us what you need</Link></p>
      </SplitSection>

      <SplitSection title="Questions"><Points items={FAQ} /></SplitSection>
    </SitePage>
  )
}
