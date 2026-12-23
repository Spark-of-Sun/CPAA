import type { Metadata } from "next"
import { Points, SitePage, SplitSection } from "@/components/site/site-page"

export const metadata: Metadata = { title: "About" }

const TEAM = [
  { name: "Ganpati Kumar Sah", role: "Backend architecture and agent loop", text: "Built the FastAPI backend, the pipeline that picks and runs tools, and the PostgreSQL storage." },
  { name: "Gulam Moinuddin", role: "Full-stack systems and integrations", text: "Built the Next.js dashboard, the integrations through Composio, and the WhatsApp webhooks." },
  { name: "Jahnavi GS", role: "Prompt design and task extraction", text: "Designed the prompts, the way tasks are found in messages, and how conversations are remembered." },
  { name: "Dhanya J", role: "Security engineering and testing", text: "Worked on access control, approval of sensitive actions, webhook signatures and keeping users’ data apart." },
]

const RESULTS = [
  { value: "49 of 50", text: "test chats where Kai kept track of the conversation across several messages" },
  { value: "50 of 50", text: "simulated attacks on data isolation blocked" },
  { value: "45 minutes", text: "saved per person per day, as reported in our two-week pilot" },
]

const BUILT = [
  { title: "Language models", text: "AWS Bedrock by default. Gemini, Claude and OpenAI models are also supported." },
  { title: "Integrations", text: "Composio links Gmail, Google Calendar, Slack and hundreds of other integrations through one interface." },
  { title: "WhatsApp", text: "Messages go through Meta’s official Cloud API, so there is no app to install." },
  { title: "Safeguards", text: "Signed webhooks, encrypted history, approval before sensitive actions, and separate data for every user." },
]

export default function AboutPage() {
  return (
    <SitePage title="Work apps are good alone and tiring together" lead="Email, calendar and chat each do their job well. Moving information between them is left to you. CPAA does that part, from the app you already have open.">
      <SplitSection title="The team" lead="CPAA is built and maintained by four software engineers.">
        <ul className="grid gap-x-10 gap-y-9 sm:grid-cols-2">
          {TEAM.map((m) => (
            <li key={m.name}>
              <p className="text-lg font-semibold">{m.name}</p>
              <p className="text-primary font-medium">{m.role}</p>
              <p className="text-muted-foreground mt-1.5 leading-relaxed">{m.text}</p>
            </li>
          ))}
        </ul>
      </SplitSection>
      <SplitSection title="Results so far" lead="From our own tests and pilot. They have not been independently checked.">
        <dl className="divide-y [&>*:first-child]:pt-0">
          {RESULTS.map((r) => (
            <div key={r.value} className="grid gap-x-8 gap-y-1 py-5 sm:grid-cols-[11rem_1fr] sm:items-baseline">
              <dt className="text-2xl font-bold tracking-tight">{r.value}</dt>
              <dd className="text-muted-foreground leading-relaxed">{r.text}</dd>
            </div>
          ))}
        </dl>
      </SplitSection>
      <SplitSection title="How it’s built"><Points columns items={BUILT} /></SplitSection>
    </SitePage>
  )
}
