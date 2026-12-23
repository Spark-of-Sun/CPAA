import type { Metadata } from "next"
import { SitePage } from "@/components/site/site-page"

export const metadata: Metadata = { title: "News" }

const POSTS = [
  { date: "24 October 2026", iso: "2026-10-24", title: "What we learned from the two-week pilot", text: "CPAA brings email, calendar and chat into one WhatsApp conversation, so there are fewer apps to check. People in the pilot reported saving 45 minutes a day." },
  { date: "20 October 2026", iso: "2026-10-20", title: "Introducing Titan", text: "Kai now has a 10-message working memory, searchable chat history, cached results, and clash checks before it books anything in Google Calendar." },
  { date: "12 October 2026", iso: "2026-10-12", title: "Finding tasks in email", text: "How Kai picks deadlines, owners and urgency out of long, messy email threads, using Composio and AWS Bedrock." },
  { date: "28 September 2026", iso: "2026-09-28", title: "CPAA public beta", text: "The first public beta: tasks across Gmail, Calendar and Slack, from WhatsApp." },
]

export default function NewsPage() {
  return (
    <SitePage title="News" lead="Releases and updates from the project.">
      <ol className="divide-y border-y">
        {POSTS.map((p) => (
          <li key={p.iso} className="grid gap-x-12 gap-y-2 py-8 lg:grid-cols-[minmax(0,1fr)_minmax(0,2fr)]">
            <time dateTime={p.iso} className="text-muted-foreground">{p.date}</time>
            <div>
              <h2 className="text-xl font-semibold tracking-tight">{p.title}</h2>
              <p className="text-muted-foreground mt-2 max-w-prose leading-relaxed">{p.text}</p>
            </div>
          </li>
        ))}
      </ol>
    </SitePage>
  )
}
